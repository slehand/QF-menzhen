package com.ruoyi.web.controller.clinic;

import com.ruoyi.common.utils.SecurityUtils;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.time.LocalDate;
import java.util.*;
import static com.ruoyi.web.controller.clinic.CoordinationService.*;

@Service
public class FulfillmentService {
    private final JdbcTemplate db;
    private final CoordinationService coord;
    private final ReferralAccess access;
    private final ExamService exams;
    private final HandoverService handovers;

    public FulfillmentService(JdbcTemplate db,CoordinationService coord,ReferralAccess access,
                              ExamService exams,HandoverService handovers) {
        this.db=db;
        this.coord=coord;
        this.access=access;
        this.exams=exams;
        this.handovers=handovers;
    }

    // Dates use local calendar days, both endpoints included. Never count individual slot rows as exams.
    private static final String RF="""
        SELECT r.referral_no no,r.appointment_id,r.target_campus_id campus_id,r.status,r.version,
          COALESCE(r.confirmed_at,r.created_at) occurred,
          IF(r.confirmed_at IS NOT NULL AND r.status IN ('SUBMITTED','ACCEPTED','REJECTED'),1,0) included,
          IF(r.status='ACCEPTED' AND d.decision='ACCEPTED',1,0) success
        FROM qf_referral_request r LEFT JOIN qf_referral_acceptance d ON d.referral_id=r.id WHERE
        """;
    private static final String EXAM="""
        SELECT x.request_no no,r.appointment_id,r.target_campus_id campus_id,x.created_at occurred,x.version,
          COALESCE(b.status,'REQUESTED') status,b.booking_no,1 included,
          IF(b.status='CONFIRMED' AND b.confirmed_at IS NOT NULL AND
            (SELECT COUNT(*) FROM qf_resource_bundle_item bi JOIN qf_resource_slot s ON s.id=bi.slot_id
              JOIN qf_exam_resource e ON e.id=s.resource_id AND e.kind=bi.kind
              WHERE bi.bundle_id=b.id AND s.begins=b.begins AND s.ends=b.ends AND s.booked>0
                AND e.campus_id=r.target_campus_id)=3,1,0) success
        FROM qf_exam_request x JOIN qf_referral_request r ON r.id=x.referral_id
        LEFT JOIN qf_resource_bundle b ON b.id=(SELECT MAX(z.id) FROM qf_resource_bundle z WHERE z.exam_id=x.id)
        WHERE
        """;
    private static final String ARRIVAL="""
        SELECT ar.arrival_no no,r.appointment_id,r.target_campus_id campus_id,ar.status,ar.version,w.begins occurred,
          IF(i.live=1 AND DATE_ADD(w.ends,INTERVAL ar.grace_minutes MINUTE)<=?,1,0) included,
          IF(ar.status='ARRIVED' AND i.fulfilled=i.allocated,1,0) success
        FROM qf_arrival_item i JOIN qf_arrival_record ar ON ar.id=i.arrival_id
        JOIN qf_arrival_window w ON w.id=ar.window_id JOIN qf_resource_bundle b ON b.id=i.bundle_id
        JOIN qf_exam_request x ON x.id=b.exam_id JOIN qf_referral_request r ON r.id=ar.referral_id WHERE
        """;

    private String deskScope() {
        access.requireRole("qf_desk");
        var sites=db.queryForList("""
            SELECT campus_id FROM qf_campus_staff WHERE active=1 AND duty='DESK' AND user_id=? ORDER BY campus_id
            """,Long.class,SecurityUtils.getUserId());
        if (sites.isEmpty()) throw fail("NO_PERMISSION","当前无院区核对权限。");
        return sites.toString();
    }

    private void metric(List<Map<String,Object>> metrics,List<Map<String,Object>> details,
                        String key,String title,String rule,List<Map<String,Object>> rows) {
        int total=0,passed=0,rejected=0;
        for (var row:rows) {
            row.put("metric",key);
            if (num(row,"included")==1) {
                total++;
                passed+=num(row,"success");
                if ("REJECTED".equals(row.get("status"))) rejected++;
            } else row.put("success",0);
            details.add(row);
        }
        metrics.add(map("key",key,"title",title,"rule",rule,"numerator",passed,"denominator",total,
            "excluded",rows.size()-total,"rejected",rejected,"percent",total==0?null:
                BigDecimal.valueOf(100L*passed).divide(BigDecimal.valueOf(total),2,RoundingMode.HALF_UP)));
    }

    @Transactional(isolation=Isolation.REPEATABLE_READ)
    public Map<String,Object> report(LocalDate from,LocalDate to,boolean freeze) {
        if (freeze || !access.role("qf_receiver")) deskScope();
        if (from==null || to==null || from.isAfter(to)) throw fail("INVALID_INPUT","请选择有效的起止日期。");
        var clock=coord.row("SELECT NOW(6) cut FROM qf_campus LIMIT 1").get("cut");
        var metrics=new ArrayList<Map<String,Object>>();
        var details=new ArrayList<Map<String,Object>>();
        String period=" HAVING DATE(occurred) BETWEEN ? AND ? AND occurred<=? ORDER BY occurred,no";
        metric(metrics,details,"referral","跨院区接收率","按提交日，已接收 / 已提交。拒收单列，待确认和撤回排除。",
            db.queryForList(RF+access.scope()+period,from,to,clock));
        metric(metrics,details,"exam","组合预约成功率","按申请日，三类资源全部确认 / 正式申请。重试按申请去重，草稿不计。",
            db.queryForList(EXAM+exams.scope()+period,from,to,clock));
        metric(metrics,details,"arrival","到场率","按窗口开始日，已核验 / 已过宽限期的有效明细。改期旧单、未到期排除。",
            db.queryForList(ARRIVAL+exams.scope()+period,clock,from,to,clock));
        var hos=new ArrayList<Map<String,Object>>();
        for (var h:handovers.list(null,null)) {
            var created=time(h.get("created_at"));
            if (created.toLocalDate().isBefore(from) || created.toLocalDate().isAfter(to) || created.isAfter(time(clock))) continue;
            hos.add(map("no",h.get("handover_no"),"status",h.get("status"),"campus_id",h.get("campus_id"),
                "version",h.get("version"),"occurred",created,"included",1,"remaining",h.get("remaining"),
                "success","COMPLETED".equals(h.get("status")) && num(h,"remaining")==0?1:0));
        }
        metric(metrics,details,"handover","行政交接完成率","按建单日，全部核销的完成单 / 全部正式交接单。拒绝计入分母，不代表诊疗完成。",hos);
        var result=map("from",from,"to",to,"as_of",time(clock),"rule_version","W6.1","metrics",metrics,"details",details);
        if (freeze) {
            String id=key();
            result.put("snapshot_id",id);
            db.update("INSERT INTO qf_fulfillment_snapshot(id,actor_id,scope_key,as_of,payload) VALUES(?,?,?,?,?)",
                id,SecurityUtils.getUserId(),deskScope(),clock,coord.encode(result));
            return snapshot(id);
        }
        return result;
    }

    Map<String,Object> snapshot(String id) {
        var row=db.queryForList("SELECT payload FROM qf_fulfillment_snapshot WHERE id=? AND actor_id=? AND scope_key=?",
            id,SecurityUtils.getUserId(),deskScope()).stream().findFirst()
            .orElseThrow(()->fail("NO_PERMISSION","当前账号或院区范围不能读取此快照。"));
        return coord.decode(row.get("payload"));
    }

    List<Map<String,Object>> history() {
        return db.queryForList("""
            SELECT id,as_of FROM qf_fulfillment_snapshot WHERE actor_id=? AND scope_key=? ORDER BY as_of DESC LIMIT 30
            """,SecurityUtils.getUserId(),deskScope());
    }
}
