package com.ruoyi.web.controller.clinic;

import com.ruoyi.common.utils.SecurityUtils;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDateTime;
import java.util.*;
import static com.ruoyi.web.controller.clinic.CoordinationService.*;

@Service
public class ArrivalService {
    private final JdbcTemplate db;
    private final CoordinationService coord;
    private final ReferralAccess access;
    private final ExamService exams;
    private final int travel, grace;

    public ArrivalService(JdbcTemplate db, CoordinationService coord, ReferralAccess access, ExamService exams,
            @Value("${QF_ARRIVAL_TRAVEL_MINUTES:30}") int travel,
            @Value("${QF_ARRIVAL_GRACE_MINUTES:15}") int grace) {
        this.db=db;
        this.coord=coord;
        this.access=access;
        this.exams=exams;
        if (travel<0 || grace<0 || travel>1440 || grace>1440) throw new IllegalArgumentException("报到间隔须为 0–1440 分钟");
        this.travel=travel;
        this.grace=grace;
    }

    public record Input(Long booking_id, Long window_id, String action, String reason,
                        String preview_id, Integer expected_version, String request_id) {}
    public record Window(Long booking_id, LocalDateTime begins, Integer capacity, String request_id) {}

    // One row per visible confirmed exam. The original visit may already have begun.
    private static final String ROWS = """
        SELECT b.id booking_id,b.booking_no,b.begins exam_begins,b.ends exam_ends,b.version booking_version,
          x.request_no,x.version exam_version,r.id referral_id,r.referral_no,r.service_id,r.service_version,
          r.appointment_id,a.number appointment_no,a.status appointment_status,r.target_campus_id,c.name campus,
          TIMESTAMP(s.visit_date,s.ends) visit_end,h.id,h.arrival_no,h.previous_id,h.window_id,
          COALESCE(h.status,'PENDING') status,COALESCE(h.version,b.version) version,h.owner_id,u.nick_name owner,
          h.handled_at,h.handled_by,h.reason,h.change_request,w.begins,w.ends,h.travel_minutes,h.grace_minutes,
          TIMESTAMPDIFF(MINUTE,TIMESTAMP(s.visit_date,s.ends),w.begins) gap_minutes,i.allocated,i.fulfilled,
          IF(a.status='BOOKED' AND s.active AND a.patient_id=r.patient_id AND r.source_snapshot=
            SHA2(CONCAT_WS('|',a.id,a.patient_id,a.status,a.schedule_id,a.dept_id,a.visit_date,s.doctor_id,
              s.visit_date,s.begins,s.ends,s.active,r.source_campus_id,v.id,v.campus_id,v.version,v.conditions),256),
            1,0) source_ok
        FROM qf_resource_bundle b JOIN qf_exam_request x ON x.id=b.exam_id
        JOIN qf_referral_request r ON r.id=x.referral_id
        JOIN qf_referral_acceptance d ON d.referral_id=r.id AND d.decision='ACCEPTED'
        JOIN qf_appointment a ON a.id=r.appointment_id JOIN qf_schedule s ON s.id=a.schedule_id
        JOIN qf_campus_service v ON v.id=r.service_id JOIN qf_campus c ON c.id=r.target_campus_id
        LEFT JOIN qf_arrival_item i ON i.bundle_id=b.id
        LEFT JOIN qf_arrival_record h ON h.id=i.arrival_id
        LEFT JOIN qf_arrival_window w ON w.id=h.window_id LEFT JOIN sys_user u ON u.user_id=h.owner_id
        WHERE b.status='CONFIRMED' AND r.status='ACCEPTED' AND
        """;

    List<Map<String,Object>> list(Long appointment, Long id, Long booking, boolean lock) {
        return db.queryForList(ROWS+exams.scope()+"""
             AND (? IS NULL OR a.id=?) AND (? IS NULL OR b.id=?)
             AND IF(? IS NULL,i.live=1 OR i.id IS NULL,h.id=?) ORDER BY b.id DESC
            """+(lock?" FOR UPDATE":""),appointment,appointment,booking,booking,id,id);
    }

    private Map<String,Object> source(Long booking,Long id,boolean lock) {
        if (booking==null && id==null) throw fail("INVALID_INPUT","请选择组合预约。");
        return list(null,id,booking,lock).stream().findFirst()
            .orElseThrow(()->fail("NO_PERMISSION","请核对已接收转介、已确认预约和检查共享权限。"));
    }

    Map<String,Object> result(String requestId) {
        var receipt=coord.result(requestId);
        if ("RESULT_UNKNOWN".equals(receipt.get("status"))) return receipt;
        if (!receipt.containsKey("arrival_no")) throw fail("NO_PERMISSION","仅可查询本人的报到回执。");
        source(null,num(receipt,"business_id"),false);
        return receipt;
    }
    Map<String,Object> detail(long id) {
        var r=source(null,id,false);
        r.put("events",coord.timeline("ARRIVAL",id));
        return r;
    }

    List<Map<String,Object>> windows(long booking) {
        access.requireRole("qf_receiver");
        var r=source(booking,null,false);
        return db.queryForList("""
            SELECT id,begins,ends,capacity,assigned,version FROM qf_arrival_window
            WHERE service_id=? AND DATE(begins)=DATE(?) ORDER BY begins
            """,r.get("service_id"),r.get("exam_begins"));
    }

    private static void requestKey(String request) {
        if (request==null || !request.matches("[A-Za-z0-9_-]{8,64}")) throw fail("INVALID_INPUT","请核对请求编号。");
    }

    @Transactional(isolation=Isolation.READ_COMMITTED)
    public Object open(Window w) {
        access.requireRole("qf_receiver");
        requestKey(w.request_id());
        long actor=SecurityUtils.getUserId();
        source(w.booking_id(),null,false);
        return coord.once(actor,w.request_id(),List.of("R09-window",w),()->{
            var r=source(w.booking_id(),null,true);
            var t=w.begins();
            int capacity=w.capacity()==null?1:w.capacity();
            if (t==null || t.getMinute()%30!=0 || t.getSecond()!=0 || t.getNano()!=0 || capacity<1 ||
                !t.toLocalDate().equals(time(r.get("exam_begins")).toLocalDate()))
                throw fail("INVALID_INPUT","请选择检查当日整点或半点，容量至少为 1。");
            need(coord.count("""
                SELECT COUNT(*) FROM qf_service_window WHERE service_id=? AND active AND ?>NOW()
                AND begins<=TIME(?) AND ends>=TIME(?) AND DATE(?)=DATE(?)
                """,r.get("service_id"),t,t,t.plusMinutes(30),t,t.plusMinutes(30))>0,"请选择服务开放时间内的未来窗口。");
            db.update("""
                INSERT INTO qf_arrival_window(service_id,begins,ends,capacity,created_by) VALUES(?,?,?,?,?)
                """,r.get("service_id"),t,t.plusMinutes(30),capacity,actor);
            return map("window_id",coord.count("SELECT LAST_INSERT_ID()"),"version",1);
        });
    }

    private record Plan(Map<String,Object> row,Map<String,Object> target,String snapshot,String action,
                        List<Map<String,Object>> related) {}

    private Map<String,Object> target(Map<String,Object> r,Input i,LocalDateTime current,boolean lock) {
        need(i.window_id()!=null && !i.window_id().equals(r.get("window_id")),"请选择新的报到窗口。");
        var w=coord.row("""
            SELECT id,begins,ends,capacity,assigned,version,TIMESTAMPDIFF(MINUTE,?,begins) gap_minutes
            FROM qf_arrival_window WHERE id=? AND service_id=?
            """+(lock?" FOR UPDATE":""),r.get("visit_end"),i.window_id(),r.get("service_id"));
        var start=time(w.get("begins"));
        var exam=time(r.get("exam_begins"));
        if (!start.isAfter(current) || !start.toLocalDate().equals(exam.toLocalDate()) ||
                start.isAfter(exam) || num(w,"gap_minutes")<travel)
            throw fail("TIME_CONFLICT","须在检查当天、检查开始前或同时报到，跨院区间隔至少 "+travel+" 分钟。");
        if (num(w,"assigned")>=num(w,"capacity")) throw fail("WINDOW_FULL","窗口已满，请重新选择。");
        need(coord.count("""
            SELECT COUNT(*) FROM qf_resource_bundle other JOIN qf_exam_request x ON x.id=other.exam_id
            JOIN qf_referral_request f ON f.id=x.referral_id JOIN qf_referral_request origin ON origin.id=?
            WHERE f.patient_id=origin.patient_id AND other.id<>? AND other.status='CONFIRMED'
              AND other.begins<? AND other.ends>?
            """,r.get("referral_id"),r.get("booking_id"),w.get("ends"),start)==0,"报到窗口与其他检查冲突。");
        need(coord.count("""
            SELECT COUNT(*) FROM qf_arrival_record h JOIN qf_referral_request f ON f.id=h.referral_id
            JOIN qf_referral_request origin ON origin.id=? JOIN qf_arrival_window w ON w.id=h.window_id
            WHERE f.patient_id=origin.patient_id AND h.status='ASSIGNED' AND w.id=?
            """,r.get("referral_id"),w.get("id"))==0,"患者在该窗口已有报到安排。");
        return w;
    }

    private Plan plan(Long id,Input i,boolean lock) {
        String action=id==null?"assign":nullable(i.action());
        if (!Set.of("assign","reschedule","request-change","check-in","no-show").contains(action)
                || (id!=null && action.equals("assign"))) throw fail("INVALID_INPUT","无效的到场动作。");
        access.requireRole(action.equals("request-change")?"qf_patient":"qf_receiver");
        var r=source(i.booking_id(),id,lock);
        need(id==null?"PENDING".equals(r.get("status")):"ASSIGNED".equals(r.get("status")),"当前状态不可办理，请刷新核对。");
        if (num(r,"source_ok")!=1 || coord.count("""
            SELECT COUNT(*) FROM qf_resource_bundle_item i JOIN qf_resource_slot s ON s.id=i.slot_id
            JOIN qf_exam_resource e ON e.id=s.resource_id AND e.kind=i.kind
            WHERE i.bundle_id=? AND e.campus_id=? AND s.begins=? AND s.ends=? AND s.booked>0
            """,r.get("booking_id"),r.get("target_campus_id"),r.get("exam_begins"),r.get("exam_ends"))!=3)
            throw fail("SOURCE_CHANGED","原挂号或已确认资源发生变化，请重新核对来源。");
        boolean move=action.equals("reschedule");
        if (nullable(i.reason()).length()>300 || ((move || action.equals("no-show") || action.equals("request-change"))
                && nullable(i.reason()).isBlank())) throw fail("INVALID_INPUT","请填写原因，最多 300 字。");
        var current=time(coord.row("SELECT NOW() t").get("t"));
        if (id!=null) {
            var deadline=time(r.get("ends")).plusMinutes(num(r,"grace_minutes"));
            switch(action) {
                case "check-in" -> need(!current.isBefore(time(r.get("begins"))) && current.isBefore(deadline),"尚未到报到时间或已超过宽限期。");
                case "no-show" -> need(!current.isBefore(deadline),"未到场登记须等到窗口结束并超过宽限期。");
                default -> {
                    need(current.isBefore(deadline),"窗口已过期，请核对未到场情况。");
                    if (!move) need(r.get("change_request")==null,"已有改期申请，请等待接收岗办理。");
                }
            }
        }
        Map<String,Object> target=id==null || move?target(r,i,current,lock):Map.of();
        var related=db.queryForList("""
            SELECT b.booking_no,b.begins,b.ends,b.version FROM qf_resource_bundle b
            JOIN qf_exam_request x ON x.id=b.exam_id JOIN qf_referral_request r ON r.id=x.referral_id
            WHERE r.appointment_id=? AND b.status='CONFIRMED' AND
            """+exams.scope()+" ORDER BY b.id",r.get("appointment_id"));
        String digest=db.queryForObject("SELECT SHA2(?,256)",String.class,
            coord.encode(List.of(action,r,target,related,nullable(i.reason()),travel,grace)));
        return new Plan(r,target,digest,action,related);
    }

    public Object preview(Long id,Input i) {
        var p=plan(id,i,false);
        var r=p.row();
        String token=key();
        db.update("""
            INSERT INTO qf_service_preview(id,user_id,action,appointment_id,service_id,referral_id,snapshot,version,expires_at)
            VALUES(?,?,'arrival',?,?,?,?,?,NOW()+INTERVAL 3 MINUTE)
            """,token,SecurityUtils.getUserId(),r.get("appointment_id"),r.get("service_id"),r.get("referral_id"),p.snapshot(),r.get("version"));
        return map("preview_id",token,"expected_version",r.get("version"),"action",p.action(),"source",r,
            "window",p.target(),"related",p.related(),"travel_minutes",travel,"grace_minutes",grace,
            "effect","仅办理报到，原挂号和已确认检查时间及资源占用保持不变。涉及临床判断请转有资质人员。");
    }

    @Transactional(isolation=Isolation.READ_COMMITTED)
    public Object command(Long id,String action,Input i) {
        requestKey(i.request_id());
        if (i.expected_version()==null || i.preview_id()==null || (id!=null && !action.equals(i.action())))
            throw fail("INVALID_INPUT","请先核对操作预览。");
        long actor=SecurityUtils.getUserId();
        var receipt=coord.once(actor,i.request_id(),List.of("R09",action,id==null?0:id,i),()->{
            var saved=coord.row("""
                SELECT snapshot,version,IF(used=0 AND expires_at>NOW(),1,0) usable FROM qf_service_preview
                WHERE id=? AND user_id=? AND action='arrival' FOR UPDATE
                """,i.preview_id(),actor);
            if (num(saved,"usable")!=1) throw fail("PREVIEW_INVALID","预览已使用或失效，请重新预览。");
            var p=plan(id,i,true);
            int version=i.expected_version();
            if (version!=num(saved,"version") || version!=num(p.row(),"version"))
                throw fail("VERSION_CONFLICT","记录已更新，请刷新重试。");
            if (!p.snapshot().equals(saved.get("snapshot"))) throw fail("SOURCE_CHANGED","来源或窗口变化，请重新预览。");
            db.update("UPDATE qf_service_preview SET used=1 WHERE id=?",i.preview_id());
            return apply(id,i,actor,p);
        });
        // A replay skips plan(), so recheck visibility even for an existing receipt.
        source(null,num(receipt,"business_id"),false);
        return receipt;
    }

    private Map<String,Object> apply(Long id,Input i,long actor,Plan p) {
        var r=p.row();
        long appointment=num(r,"appointment_id");
        String action=p.action(),no=str(r,"arrival_no");
        int version=i.expected_version()+1;
        String status="ASSIGNED",next="check-in";
        if (id==null || action.equals("reschedule")) {
            if (id!=null) {
                finish(id,actor,"RESCHEDULED",i.reason());
                db.update("UPDATE qf_arrival_item SET live=NULL WHERE arrival_id=?",id);
                need(db.update("UPDATE qf_arrival_window SET assigned=assigned-1,version=version+1 WHERE id=? AND assigned>0",
                    r.get("window_id"))==1,"原窗口数量异常。");
                coord.record("ARRIVAL",id,appointment,actor,version,action,"RESCHEDULED",i.reason(),"lookup");
            }
            if (db.update("""
                UPDATE qf_arrival_window SET assigned=assigned+1,version=version+1 WHERE id=? AND assigned<capacity
                """,i.window_id())!=1) throw fail("WINDOW_FULL","窗口已满，请重新选择。");
            no="AR"+key();
            version=1;
            db.update("""
                INSERT INTO qf_arrival_record(arrival_no,referral_id,window_id,owner_id,status,previous_id,travel_minutes,grace_minutes)
                VALUES(?,?,?,?,'ASSIGNED',?,?,?)
                """,no,r.get("referral_id"),i.window_id(),actor,id,travel,grace);
            id=coord.count("SELECT LAST_INSERT_ID()");
            db.update("INSERT INTO qf_arrival_item(arrival_id,bundle_id) VALUES(?,?)",id,r.get("booking_id"));
        } else if (action.equals("request-change")) {
            db.update("UPDATE qf_arrival_record SET change_request=?,version=version+1 WHERE id=?",i.reason(),id);
            next="reschedule";
        } else {
            boolean arrived=action.equals("check-in");
            status=arrived?"ARRIVED":"NO_SHOW";
            next=arrived?"handover":"manual-review";
            finish(id,actor,status,i.reason());
            if (arrived) db.update("UPDATE qf_arrival_item SET fulfilled=1 WHERE arrival_id=?",id);
        }
        var result=coord.record("ARRIVAL",id,appointment,actor,version,action,status,no,next);
        result.put("arrival_no",no);
        return result;
    }

    private void finish(long id,long actor,String status,String reason) {
        need(db.update("""
            UPDATE qf_arrival_record SET status=?,handled_at=NOW(),handled_by=?,reason=?,version=version+1
            WHERE id=? AND status='ASSIGNED'
            """,status,actor,reason,id)==1,"到场单已处理，请刷新。");
    }
}
