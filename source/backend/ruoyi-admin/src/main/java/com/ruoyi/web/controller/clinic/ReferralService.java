package com.ruoyi.web.controller.clinic;

import com.ruoyi.common.utils.SecurityUtils;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;

import java.util.List;
import java.util.Map;
import static com.ruoyi.web.controller.clinic.CoordinationService.*;

@Service
public class ReferralService {
    private final JdbcTemplate db;
    private final CoordinationService coord;
    private final ClinicService clinic;
    private final ReferralAccess access;

    public ReferralService(JdbcTemplate db, CoordinationService coord, ClinicService clinic, ReferralAccess access) {
        this.db=db;
        this.coord=coord;
        this.clinic=clinic;
        this.access=access;
    }

    public record Input(Long appointment_id, Long service_id, String action, String preview_id,
                        Integer expected_version, String request_id, String reason) {}

    public Object campuses() {
        access.scope();
        return db.queryForList("SELECT id,code,name FROM qf_campus WHERE active=1");
    }

    public Object services(Long campus, Long service) {
        access.scope();
        return db.queryForList("""
            SELECT s.id,s.campus_id,c.name campus,s.name,s.service_code,s.version,s.conditions,
              s.dept_id,d.name department,s.doctor_id,p.name doctor,w.id window_id,w.begins,w.ends
            FROM qf_campus_service s JOIN qf_campus c ON c.id=s.campus_id
            JOIN qf_department d ON d.id=s.dept_id JOIN qf_doctor p ON p.id=s.doctor_id AND p.dept_id=d.id
            JOIN qf_service_window w ON w.service_id=s.id
            WHERE s.active AND c.active AND w.active AND s.valid_from<=CURDATE()
              AND (s.valid_to IS NULL OR s.valid_to>CURDATE())
              AND (? IS NULL OR c.id=?) AND (? IS NULL OR s.id=?) ORDER BY c.id,s.id,w.begins
            """,campus,campus,service,service);
    }

    public List<Map<String,Object>> query(Long id, Long appointment, Long campus, String status,String date,String owner) {
        return db.queryForList("""
            SELECT r.id,r.referral_no,r.appointment_id,r.source_campus_id,r.target_campus_id,
              r.service_id,s.name service,r.service_version,r.status,r.version,r.created_at,r.confirmed_at,
              t.decision,t.reason,t.created_at decided_at,s.conditions,a.number appointment_no,
              u.nick_name owner, v.nick_name receiver, d.name department,
              (r.owner_id=? OR r.patient_id=?) can_withdraw
            FROM qf_referral_request r JOIN qf_campus_service s ON s.id=r.service_id
            JOIN qf_department d ON d.id=s.dept_id JOIN qf_appointment a ON a.id=r.appointment_id
            JOIN sys_user u ON u.user_id=r.owner_id
            LEFT JOIN qf_referral_acceptance t ON t.referral_id=r.id
            LEFT JOIN sys_user v ON v.user_id=t.receiver_id WHERE
            """ + access.scope() + """
              AND (? IS NULL OR r.id=?) AND (? IS NULL OR r.appointment_id=?)
              AND (? IS NULL OR r.target_campus_id=?) AND (? IS NULL OR r.status=?)
              AND (? IS NULL OR DATE(r.created_at)=?) AND (? IS NULL OR u.nick_name LIKE CONCAT('%',?,'%'))
              ORDER BY r.id DESC
            """,SecurityUtils.getUserId(),SecurityUtils.getUserId(),id,id,appointment,appointment,campus,campus,
                status,status,date,date,owner,owner);
    }

    public Map<String,Object> detail(long id) {
        return query(id,null,null,null,null,null).stream().findFirst().orElseThrow(ReferralService::denied);
    }

    private static ClinicService.Failure denied() {
        return fail("CAMPUS_ACCESS_DENIED","没有此转介的院区或患者授权。");
    }

    private void checkAction(String action) {
        switch (action) {
            case "create" -> access.requireRole("qf_desk");
            case "confirm" -> access.requireRole("qf_patient");
            case "accept","reject" -> access.requireRole("qf_receiver");
            case "withdraw" -> {
                if (!access.role("qf_patient")) access.requireRole("qf_desk");
            }
            default -> throw fail("INVALID_INPUT","请选择转介动作。");
        }
    }

    private Map<String,Object> current(long id,String action,boolean lock) {
        String scope = switch (action) {
            case "accept","reject" -> access.receiverScope();
            case "confirm" -> "r.patient_id="+SecurityUtils.getUserId();
            default -> access.scope();
        };
        var r=db.queryForList("SELECT r.* FROM qf_referral_request r WHERE r.id=? AND "+scope+
            (lock ? " FOR UPDATE" : ""),id).stream().findFirst().orElseThrow(ReferralService::denied);
        if ("withdraw".equals(action) && num(r,"owner_id")!=SecurityUtils.getUserId()
                && num(r,"patient_id")!=SecurityUtils.getUserId()) throw denied();
        transition(str(r,"status"),action);
        return r;
    }

    static String transition(String status,String action) {
        return switch (status+"/"+action) {
            case "WAIT_PATIENT/confirm" -> "SUBMITTED";
            case "SUBMITTED/accept" -> "ACCEPTED";
            case "SUBMITTED/reject" -> "REJECTED";
            case "WAIT_PATIENT/withdraw","SUBMITTED/withdraw" -> "WITHDRAWN";
            default -> throw fail("STATE_CONFLICT","当前转介状态不能执行此操作。");
        };
    }

    // V4 has no appointment version. Include mutable source fields but not unrelated changes in remaining seats.
    private Map<String,Object> source(long appointment,long service,boolean create,boolean lock) {
        return source(appointment,service,create,lock,false);
    }

    // Accepted transfers keep their approved service revision even after catalog updates.
    Map<String,Object> examSource(Map<String,Object> r,boolean lock) {
        var data=source(num(r,"appointment_id"),num(r,"service_id"),false,lock,true);
        if (!data.get("snapshot").equals(r.get("source_snapshot"))) throw changed();
        return data;
    }

    private Map<String,Object> source(long appointment,long service,boolean create,boolean lock,boolean accepted) {
        var base=coord.row("SELECT patient_id,schedule_id FROM qf_appointment WHERE id=?",appointment);
        if (lock) {
            clinic.lockPatient(num(base,"patient_id"));
            coord.row("SELECT id FROM qf_schedule WHERE id=? FOR UPDATE",base.get("schedule_id"));
            if (accepted) coord.row("SELECT id FROM qf_appointment WHERE id=? FOR UPDATE",appointment);
        }
        var data=coord.row("""
            SELECT a.id appointment_id,a.number,a.patient_id,a.schedule_id,a.status,b.visit_date,b.begins,b.ends,
              c.id source_id,s.campus_id target_id,s.id service_id,s.version,s.conditions,
              SHA2(CONCAT_WS('|',a.id,a.patient_id,a.status,a.schedule_id,a.dept_id,a.visit_date,b.doctor_id,
                b.visit_date,b.begins,b.ends,b.active,c.id,s.id,s.campus_id,s.version,s.conditions),256) snapshot,
              IF(a.status='BOOKED' AND b.active AND TIMESTAMP(b.visit_date,b.begins)>NOW(),1,0) booked,
              IF((s.active OR ?) AND c.active AND t.active AND c.id<>t.id AND s.dept_id=a.dept_id
                AND s.valid_from<=CURDATE() AND (s.valid_to IS NULL OR s.valid_to>CURDATE())
                AND EXISTS(SELECT 1 FROM qf_service_window w WHERE w.service_id=s.id AND w.active),1,0) eligible
            FROM qf_appointment a JOIN qf_schedule b ON b.id=a.schedule_id
            LEFT JOIN qf_week5_source m ON m.appointment_id=a.id
            JOIN qf_campus c ON c.id=COALESCE(m.campus_id,(SELECT id FROM qf_campus WHERE code='MAIN'))
            JOIN qf_campus_service s ON s.id=? JOIN qf_campus t ON t.id=s.campus_id WHERE a.id=?
            """+(lock && !accepted ? " FOR UPDATE" : ""),accepted,service,appointment);
        if (create && coord.count("""
            SELECT COUNT(*) FROM qf_campus_staff WHERE user_id=? AND duty='DESK' AND active AND campus_id=?
            """,SecurityUtils.getUserId(),data.get("source_id"))==0) throw denied();
        if (num(data,"booked")!=1 || num(data,"patient_id")!=num(base,"patient_id")
                || num(data,"schedule_id")!=num(base,"schedule_id")) throw changed();
        if (num(data,"eligible")!=1) throw fail("SERVICE_UNAVAILABLE","请核对院区、科室和服务有效期。");
        return data;
    }

    @Transactional(isolation=Isolation.READ_COMMITTED)
    public Object preview(Long id,Input i) {
        String action=id==null ? "create" : String.valueOf(i.action());
        if (id!=null && action.equals("create")) throw fail("INVALID_INPUT","不能重复登记。");
        checkAction(action);
        var r=id==null ? null : current(id,action,false);
        if (r==null && (i.appointment_id()==null || i.service_id()==null))
            throw fail("INVALID_INPUT","请选择原挂号和目标服务。");
        long a=r==null ? i.appointment_id() : num(r,"appointment_id");
        long s=r==null ? i.service_id() : num(r,"service_id");
        boolean withdraw=action.equals("withdraw");
        var src=withdraw ? r : source(a,s,r==null,false);
        String snapshot=str(src,withdraw ? "source_snapshot" : "snapshot");
        if (r!=null && !snapshot.equals(r.get("source_snapshot"))) throw changed();
        long version=num(r==null ? src : r,"version");
        String token=key();
        db.update("""
            INSERT INTO qf_service_preview(id,user_id,action,appointment_id,service_id,referral_id,snapshot,version,expires_at)
            VALUES(?,?,?,?,?,?,?,?,DATE_ADD(NOW(),INTERVAL 3 MINUTE))
            """,token,SecurityUtils.getUserId(),action,a,s,id,snapshot,version);
        return map("preview_id",token,"expected_version",version,"action",action,"appointment_id",a,
            "service_id",s,"service_version",withdraw ? r.get("service_version") : src.get("version"),
            "conditions",src.get("conditions"),"source_snapshot",snapshot,"expires_in",180,
            "visit_date",src.get("visit_date"),"begins",src.get("begins"),"ends",src.get("ends"),
            "target_campus_id",src.get(withdraw ? "target_campus_id" : "target_id"),
            "effect",action.equals("confirm") ? "授权目标院区查看本转介行政摘要，不含患者材料" : "保留原挂号与已有检查");
    }

    private static ClinicService.Failure changed() {
        return fail("SOURCE_CHANGED","来源或规则发生变化，请重新预览。");
    }

    @Transactional(isolation=Isolation.READ_COMMITTED)
    public Object execute(long id,String action,Input i) {
        checkAction(action);
        if (i.request_id()==null || !i.request_id().matches("[A-Za-z0-9_-]{8,64}") ||
            i.preview_id()==null || i.expected_version()==null)
            throw fail("INVALID_INPUT","需要请求号、预览号和版本。");
        long actor=SecurityUtils.getUserId();
        return coord.once(actor,i.request_id(),List.of("R06",action,id,i),()->apply(actor,id,action,i));
    }

    private Map<String,Object> apply(long actor,long id,String action,Input i) {
        var p=coord.row("""
            SELECT *,IF(expires_at>NOW() AND used=0,1,0) usable FROM qf_service_preview
            WHERE id=? AND user_id=? AND action=? AND COALESCE(referral_id,0)=? FOR UPDATE
            """,i.preview_id(),actor,action,id);
        if (num(p,"usable")!=1) throw fail("PREVIEW_INVALID","预览已过期或使用。");
        if ((i.appointment_id()!=null && i.appointment_id()!=num(p,"appointment_id"))
                || (i.service_id()!=null && i.service_id()!=num(p,"service_id"))) throw changed();
        if (num(p,"version")!=i.expected_version()) throw fail("VERSION_CONFLICT","请刷新版本。");
        long a=num(p,"appointment_id"), s=num(p,"service_id");
        boolean create=action.equals("create");
        var r=create ? null : current(id,action,true);
        if (r!=null && num(r,"version")!=i.expected_version()) throw fail("VERSION_CONFLICT","请重新预览。");
        if (!action.equals("withdraw")) {
            var src=source(a,s,create,true);
            if (!src.get("snapshot").equals(p.get("snapshot"))) throw changed();
            if (create) return create(actor,i,src);
        }
        String status=transition(str(r,"status"),action);
        if (action.equals("confirm")) {
            db.update("""
                INSERT INTO qf_service_authorization(referral_id,patient_id,campus_id,scope)
                VALUES(?,?,?,'REFERRAL')
                """,id,actor,r.get("target_campus_id"));
        } else if (action.equals("withdraw")) {
            db.update("UPDATE qf_service_authorization SET active=0 WHERE referral_id=?",id);
        } else {
            if (action.equals("reject") && (i.reason()==null || i.reason().isBlank() || i.reason().length()>300))
                throw fail("INVALID_INPUT","拒收原因须为 1 至 300 字。");
            db.update("INSERT INTO qf_referral_acceptance(referral_id,receiver_id,decision,reason) VALUES(?,?,?,?)",
                id,actor,status,action.equals("reject") ? i.reason() : null);
        }
        db.update("""
            UPDATE qf_referral_request SET status=?,version=version+1,
              confirmed_at=IF(?='SUBMITTED',NOW(),confirmed_at) WHERE id=?
            """,status,status,id);
        return receipt(i,id,a,actor,i.expected_version()+1,action,status,str(r,"referral_no"));
    }

    private Map<String,Object> create(long actor,Input i,Map<String,Object> src) {
        long a=num(src,"appointment_id"),s=num(src,"service_id");
        need(coord.count("SELECT COUNT(*) FROM qf_referral_request WHERE appointment_id=? AND service_id=? AND pending=1",
            a,s)==0,"已有待处理转介。");
        String no="RF"+key();
        db.update("""
            INSERT INTO qf_referral_request(referral_no,appointment_id,patient_id,source_campus_id,target_campus_id,
              service_id,service_version,source_snapshot,owner_id,status) VALUES(?,?,?,?,?,?,?,?,?,'WAIT_PATIENT')
            """,no,a,src.get("patient_id"),src.get("source_id"),src.get("target_id"),s,src.get("version"),src.get("snapshot"),actor);
        long id=db.queryForObject("SELECT id FROM qf_referral_request WHERE referral_no=?",Long.class,no);
        return receipt(i,id,a,actor,1,"create","WAIT_PATIENT",no);
    }

    private Map<String,Object> receipt(Input i,long id,long a,long actor,int version,String action,String status,String no) {
        db.update("UPDATE qf_service_preview SET used=1 WHERE id=?",i.preview_id());
        String next=switch (status) {
            case "WAIT_PATIENT" -> "confirm";
            case "SUBMITTED" -> "receive";
            case "ACCEPTED" -> "exam-application";
            default -> "closed";
        };
        var result=coord.record("REFERRAL",id,a,actor,version,action,status,no,next);
        result.put("referral_no",no);
        return result;
    }
}
