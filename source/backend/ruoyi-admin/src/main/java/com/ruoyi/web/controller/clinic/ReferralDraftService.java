package com.ruoyi.web.controller.clinic;

import com.ruoyi.common.utils.SecurityUtils;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDateTime;
import java.util.*;
import static com.ruoyi.web.controller.clinic.CoordinationService.*;

/** R08 tools. The only agent write is an administrative draft with its evidence. */
@Service
public class ReferralDraftService {
    private final JdbcTemplate db;
    private final CoordinationService coord;
    private final ReferralAccess access;
    private final ReferralService referrals;
    private final ExamService exams;

    public ReferralDraftService(JdbcTemplate db,CoordinationService coord,ReferralAccess access,
                                ReferralService referrals,ExamService exams) {
        this.db=db;
        this.coord=coord;
        this.access=access;
        this.referrals=referrals;
        this.exams=exams;
    }

    public record Paper(long appointment_id,long service_id,String request_no,String item_name) {}
    public record Input(String request_no,String campus,String appointment_no,LocalDateTime desired,
                        String trace_id,String source_snapshot,List<Map<String,String>> evidence) {}

    @Transactional(isolation=Isolation.READ_COMMITTED)
    public Object intake(Paper p) {
        access.requireRole("qf_desk");
        if (p.request_no()==null || !p.request_no().matches("[A-Za-z0-9_-]{1,40}") || p.item_name()==null
            || p.item_name().isBlank() || p.item_name().length()>80) throw fail("INVALID_INPUT","请核对纸质申请号和项目。");
        referrals.source(p.appointment_id(),p.service_id(),true,true);
        need(coord.count("SELECT COUNT(*) FROM qf_exam_request WHERE request_no=?",p.request_no())==0,"申请号已使用。");
        db.update("""
            INSERT INTO qf_exam_intake(request_no,appointment_id,service_id,item_name,created_by)
            VALUES(?,?,?,?,?)
            """,p.request_no(),p.appointment_id(),p.service_id(),p.item_name().trim(),SecurityUtils.getUserId());
        return map("request_no",p.request_no());
    }

    private static ClinicService.Failure denied() { return fail("NO_PERMISSION","申请不存在或无权查看。"); }

    private Map<String,Object> application(String no) {
        var registered=db.queryForList("""
            SELECT x.request_no,x.item_name,r.appointment_id,r.service_id,x.id exam_id FROM qf_exam_request x
            JOIN qf_referral_request r ON x.referral_id=r.id WHERE x.request_no=? AND
            """+exams.scope(),no);
        if (!registered.isEmpty()) return registered.get(0);
        if (access.role("qf_receiver")) throw denied();
        long actor=SecurityUtils.getUserId();
        String scope=access.role("qf_patient") ? "a.patient_id=?" :
            "EXISTS(SELECT 1 FROM qf_campus_staff f JOIN qf_campus c ON c.id=f.campus_id "+
            "WHERE f.user_id=? AND f.active AND f.duty='DESK' AND c.code='MAIN')";
        return db.queryForList("""
            SELECT x.request_no,x.item_name,x.appointment_id,x.service_id FROM qf_exam_intake x
            JOIN qf_appointment a ON a.id=x.appointment_id WHERE x.request_no=? AND
            """+scope,no,actor).stream().findFirst().orElseThrow(ReferralDraftService::denied);
    }

    public Map<String,Object> validate(Input i) { return inspect(i,false); }

    private Map<String,Object> inspect(Input i,boolean lock) {
        var x=application(i.request_no());
        if (access.role("qf_receiver")) {
            if (lock) throw denied();
            return map("receiver",true,"request_no",x.get("request_no"),"exam_id",x.get("exam_id"));
        }
        long appointment=num(x,"appointment_id"),service=num(x,"service_id");
        var source=referrals.source(appointment,service,access.role("qf_desk"),lock);
        var target=coord.row("""
            SELECT c.name campus,c.code,s.name service,d.name department FROM qf_campus_service s
            JOIN qf_campus c ON c.id=s.campus_id JOIN qf_department d ON d.id=s.dept_id WHERE s.id=?
            """,service);
        List<String> problems=new ArrayList<>();
        if (i.appointment_no()!=null && !i.appointment_no().equalsIgnoreCase(str(source,"number")))
            problems.add("指定的原挂号与申请不一致，请核对凭证号。");
        if (i.campus()!=null && !i.campus().equals(target.get("code")))
            problems.add("目标院区与人工申请不一致，请前台核对。");
        if (coord.count("SELECT COUNT(*) FROM qf_referral_request WHERE appointment_id=? AND service_id=? AND pending=1",
            appointment,service)>0) problems.add("同一服务已有待办转介，请先查看处理进度。");
        if (x.get("exam_id")!=null && coord.count("SELECT COUNT(*) FROM qf_resource_bundle WHERE exam_id=? AND live=1",
            x.get("exam_id"))>0) problems.add("已有保留或确认的组合预约，请先核对预约记录。");
        var result=map("appointment_id",appointment,"appointment_no",source.get("number"),"request_no",x.get("request_no"),
            "item_name",x.get("item_name"),"service_id",service,"service_version",source.get("version"),
            "campus",target.get("campus"),"org",target.get("code"),"department",target.get("department"),
            "service",target.get("service"),"conditions",source.get("conditions"),"source_snapshot",source.get("snapshot"),
            "visit",source.get("visit_date")+" "+source.get("begins")+"–"+source.get("ends"),
            "desired",i.desired()==null?null:i.desired().toString(),"problems",problems);
        if (i.desired()==null) {
            problems.add("请明确希望办理的日期和时间，例如明天 11:00。");
            return result;
        }
        var start=i.desired();
        if (!start.isAfter(now())) problems.add("意向时间已过，请重新指定。");
        var windows=db.queryForList("""
            SELECT s.ends,COUNT(DISTINCT e.kind) types FROM qf_resource_slot s
            JOIN qf_exam_resource e ON e.id=s.resource_id WHERE e.campus_id=? AND s.begins=?
              AND e.active AND s.active AND s.held+s.booked<s.capacity
            GROUP BY s.ends HAVING COUNT(DISTINCT e.kind)=3 ORDER BY s.ends
            """,source.get("target_id"),start);
        result.put("complete_windows",windows.size());
        if (windows.isEmpty()) problems.add("该时刻没有设备、场地、人员同时可用的完整时段。");
        try {
            exams.checkTime(map("service_id",service,"patient_id",source.get("patient_id")),start,
                windows.isEmpty()?start.plusMinutes(1):time(windows.get(0).get("ends")),0);
        } catch (ClinicService.Failure e) {
            if (!Set.of("TIME_CONFLICT","OUTSIDE_WINDOW").contains(e.code)) throw e;
            problems.add(e.getMessage());
        }
        return result;
    }

    @Transactional(isolation=Isolation.READ_COMMITTED)
    public Map<String,Object> save(Input i) {
        if (i.trace_id()==null || !i.trace_id().matches("[0-9a-f]{20}") || i.evidence()==null
            || i.evidence().isEmpty() || i.evidence().size()>12)
            throw fail("INVALID_INPUT","缺少追踪号或有效依据。");
        long actor=SecurityUtils.getUserId();
        return coord.once(actor,"R08_"+i.trace_id(),i,()->{
            var data=inspect(i,true);
            need(((List<?>)data.get("problems")).isEmpty() && data.get("source_snapshot").equals(i.source_snapshot()),
                "来源或时段已变化，请重新核对。");
            String no="DF"+key();
            data.put("draft_no",no);
            data.put("trace_id",i.trace_id());
            data.put("reason","依据人工检查申请，拟由目标院区受理行政服务。");
            db.update("""
                INSERT INTO qf_referral_draft(draft_no,trace_id,creator_id,appointment_id,request_no,
                  service_id,service_version,snapshot,evidence) VALUES(?,?,?,?,?,?,?,?,?)
                """,no,i.trace_id(),actor,data.get("appointment_id"),data.get("request_no"),data.get("service_id"),
                data.get("service_version"),coord.encode(data),coord.encode(i.evidence()));
            return data;
        });
    }

    public Object detail(String no) {
        var row=coord.row("SELECT * FROM qf_referral_draft WHERE draft_no=?",no);
        if (access.role("qf_receiver")) throw denied();
        application(str(row,"request_no"));
        return coord.decode(row.get("snapshot"));
    }
}
