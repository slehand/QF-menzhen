package com.ruoyi.web.controller.clinic;

import com.ruoyi.common.utils.SecurityUtils;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;

import java.util.*;
import static com.ruoyi.web.controller.clinic.CoordinationService.*;

@Service
public class HandoverService {
    private final JdbcTemplate db;
    private final CoordinationService coord;
    private final ReferralAccess access;
    private final ExamService exams;
    private final int authHours, dueHours;

    public HandoverService(JdbcTemplate db, CoordinationService coord, ReferralAccess access, ExamService exams,
            @Value("${QF_MATERIAL_AUTH_HOURS:72}") int authHours,
            @Value("${QF_MATERIAL_DUE_HOURS:48}") int dueHours) {
        this.db=db;
        this.coord=coord;
        this.access=access;
        this.exams=exams;
        if (authHours<1 || dueHours<1 || authHours>8760 || dueHours>8760)
            throw new IllegalArgumentException("材料授权和补交时限须为 1–8760 小时");
        this.authHours=authHours;
        this.dueHours=dueHours;
    }

    public record Input(String action,List<Long> arrival_ids,List<Long> item_ids,Long receiver_id,
                        String reason,String preview_id,Integer expected_version,String request_id) {}
    private static final Map<String,String> SUMMARY=Map.of(
        "IDENTITY","教学模拟身份核验摘要已提供",
        "APPLICATION","教学检查申请摘要已提供",
        "REFERRAL","教学转介受理凭证摘要已提供");
    private static final String SOURCE="""
        JOIN qf_arrival_record ar ON ar.id=i.arrival_id
        JOIN qf_resource_bundle b ON b.id=i.bundle_id
        JOIN qf_exam_request x ON x.id=b.exam_id
        JOIN qf_referral_request r ON r.id=x.referral_id AND r.id=ar.referral_id
        JOIN qf_appointment a ON a.id=r.appointment_id
        """;
    private static final String ITEMS="""
        FROM qf_material_item m JOIN qf_handover_source l ON l.material_id=m.id
        JOIN qf_arrival_item i ON i.id=l.arrival_item_id
        """+SOURCE;
    private static final String VALID="""
        g.valid_to>NOW() AND g.patient_id=h.patient_id AND g.scope='ADMIN_SUMMARY'
        AND EXISTS(SELECT 1 FROM qf_campus_staff f JOIN sys_user u ON u.user_id=f.user_id
          JOIN sys_user_role ur ON ur.user_id=u.user_id JOIN sys_role sr ON sr.role_id=ur.role_id
          WHERE f.user_id=g.receiver_id AND f.campus_id=h.campus_id AND f.active AND f.duty='RECEIVE'
          AND u.status='0' AND u.del_flag='0' AND sr.role_key='qf_receiver' AND sr.status='0' AND sr.del_flag='0')
        """;

    // All linked arrivals must be visible. A referral or exam grant alone never unlocks a handover.
    private String scope() {
        String all=" NOT EXISTS(SELECT 1 "+ITEMS+" WHERE m.handover_id=h.id AND NOT ("+exams.scope()+"))";
        if (access.role("qf_receiver"))
            return all+" AND g.receiver_id="+SecurityUtils.getUserId()+" AND "+VALID;
        if (access.role("qf_patient")) return all+" AND h.patient_id="+SecurityUtils.getUserId();
        access.requireRole("qf_desk");
        return all;
    }

    List<Map<String,Object>> list(Long appointment,Long id) {
        return db.queryForList("""
            SELECT h.id,h.handover_no,h.campus_id,c.name campus,h.status,h.version,h.created_at,h.closed_at,
              h.notified_at,h.due_at,h.applicant_id,u.nick_name applicant,g.receiver_id,v.nick_name receiver,g.valid_to,
              IF(h.due_at<=NOW() AND t.missing>0 AND h.status<>'REJECTED',1,0) overdue,
              t.arrival_ids,t.total,t.missing,t.accepted,t.completed,t.total-t.completed remaining,IF(
            """+VALID+"""
              ,1,0) authorized
            FROM qf_service_handover h JOIN qf_campus c ON c.id=h.campus_id
            JOIN sys_user u ON u.user_id=h.applicant_id
            JOIN (SELECT m.handover_id,CAST(GROUP_CONCAT(DISTINCT i.arrival_id ORDER BY i.arrival_id) AS CHAR) arrival_ids,COUNT(*) total,SUM(m.status='MISSING') missing,
                    SUM(m.status='ACCEPTED') accepted,SUM(l.settled) completed
                  FROM qf_material_item m JOIN qf_handover_source l ON l.material_id=m.id
                  JOIN qf_arrival_item i ON i.id=l.arrival_item_id GROUP BY m.handover_id) t
              ON t.handover_id=h.id
            LEFT JOIN qf_material_authorization g ON g.handover_id=h.id AND g.active=1
            LEFT JOIN sys_user v ON v.user_id=g.receiver_id
            WHERE (? IS NULL OR h.id=?) AND (? IS NULL OR EXISTS(SELECT 1
            """+ITEMS+" WHERE m.handover_id=h.id AND a.id=?)) AND "+scope()+" ORDER BY h.id DESC",
            id,id,appointment,appointment);
    }

    private static ClinicService.Failure denied() {
        return fail("NO_PERMISSION","请核对所属院区、检查共享和指定接收人的材料授权。");
    }

    private Map<String,Object> visible(long id) {
        return list(null,id).stream().findFirst().orElseThrow(HandoverService::denied);
    }

    private List<Map<String,Object>> receivers(long campus) {
        return db.queryForList("""
            SELECT DISTINCT u.user_id id,u.nick_name name FROM qf_campus_staff f
            JOIN sys_user u ON u.user_id=f.user_id JOIN sys_user_role ur ON ur.user_id=u.user_id
            JOIN sys_role sr ON sr.role_id=ur.role_id
            WHERE f.campus_id=? AND f.duty='RECEIVE' AND f.active AND u.status='0' AND u.del_flag='0'
              AND sr.role_key='qf_receiver' AND sr.status='0' AND sr.del_flag='0' ORDER BY u.user_id
            """,campus);
    }

    private List<Map<String,Object>> lines(long id,boolean lock) {
        String summary=access.role("qf_desk")?"NULL":"m.summary";
        return db.queryForList("""
            SELECT m.id,m.kind,m.status,m.supplied_at,m.accepted_by,m.accepted_at,m.confirmed_by,m.confirmed_at,
              l.allocated,l.settled,l.arrival_item_id,ar.arrival_no,ar.version arrival_version,b.booking_no,
              x.request_no,x.version exam_version,r.referral_no,r.id referral_id,r.service_id,r.service_version,
              a.id appointment_id,a.number appointment_no,a.status appointment_status,
            """+summary+" summary "+ITEMS+" WHERE m.handover_id=? ORDER BY m.id"+(lock?" FOR UPDATE":""),id);
    }

    @Transactional(readOnly=true,isolation=Isolation.REPEATABLE_READ)
    public Object detail(long id) {
        var row=visible(id);
        row.put("items",lines(id,false));
        row.put("events",coord.timeline("HANDOVER",id));
        row.put("reason",coord.row("SELECT reason FROM qf_service_handover WHERE id=?",id).get("reason"));
        if (access.role("qf_patient")) row.put("receivers",receivers(num(row,"campus_id")));
        return row;
    }

    Object result(String key) {
        var r=coord.result(key);
        if ("RESULT_UNKNOWN".equals(r.get("status"))) return r;
        if (!r.containsKey("handover_no")) throw denied();
        visible(num(r,"business_id"));
        return r;
    }

    List<Map<String,Object>> candidates(Long appointment) {
        access.requireRole("qf_desk");
        return sources(null,appointment,false);
    }

    private List<Map<String,Object>> sources(Long arrival,Long appointment,boolean lock) {
        return db.queryForList("""
            SELECT ar.id,ar.arrival_no,ar.version,i.id arrival_item_id,b.booking_no,x.request_no,
              r.id referral_id,r.service_id,r.target_campus_id,r.patient_id,r.referral_no,a.id appointment_id,
              a.number appointment_no,c.name campus FROM qf_arrival_item i
            """+SOURCE+"""
            JOIN qf_campus c ON c.id=r.target_campus_id
            WHERE ar.status='ARRIVED' AND i.live=1 AND i.fulfilled=1 AND b.status='CONFIRMED'
              AND r.status='ACCEPTED' AND a.patient_id=r.patient_id AND a.status='BOOKED'
              AND (? IS NULL OR ar.id=?) AND (? IS NULL OR a.id=?)
              AND NOT EXISTS(SELECT 1 FROM qf_handover_source l WHERE l.arrival_item_id=i.id AND l.live=1)
              AND
            """+access.scope()+" ORDER BY ar.id"+(lock?" FOR UPDATE":""),arrival,arrival,appointment,appointment);
    }

    private record Plan(Map<String,Object> header,List<Map<String,Object>> rows,String action,String digest) {}

    private List<Long> ids(List<Long> values) {
        if (values==null || values.isEmpty() || values.contains(null) || new HashSet<>(values).size()!=values.size())
            throw fail("INVALID_INPUT","请选择不重复的明细。");
        return values.stream().sorted().toList();
    }

    private Plan plan(Long id,Input i,boolean lock) {
        String action=id==null?"create":nullable(i.action());
        List<Map<String,Object>> rows=new ArrayList<>();
        Map<String,Object> h;
        if (id==null) {
            access.requireRole("qf_desk");
            for (long ar:ids(i.arrival_ids())) {
                var r=sources(ar,null,lock).stream().findFirst().orElseThrow(HandoverService::denied);
                if (!rows.isEmpty()) need(num(r,"patient_id")==num(rows.get(0),"patient_id") &&
                    num(r,"target_campus_id")==num(rows.get(0),"target_campus_id"),"仅可汇总同一患者、同一目标院区的到场记录。");
                rows.add(r);
            }
            h=map("version",1);
        } else {
            boolean patient=Set.of("authorize","revoke","supplement").contains(action);
            access.requireRole(patient?"qf_patient":"qf_receiver");

            h=visible(id);
            rows=lines(id,lock);
            if (lock) h=visible(id);
            validate(action,h,rows,i);
        }
        String digest=db.queryForObject("SELECT SHA2(?,256)",String.class,
            coord.encode(Arrays.asList(id,action,h,rows,i.item_ids(),i.receiver_id(),i.reason(),authHours,dueHours)));
        return new Plan(h,rows,action,digest);
    }

    private void validate(String action,Map<String,Object> h,List<Map<String,Object>> rows,Input i) {
        boolean closed=Set.of("COMPLETED","REJECTED").contains(h.get("status"));
        if (action.equals("revoke")) {
            need(h.get("receiver_id")!=null,"当前无可撤销的授权。");
            return;
        }
        need(!closed,"交接已结束，请查看历史凭证。");
        if (action.equals("authorize")) {
            need(num(h,"authorized")==0,"请先撤销原授权。");
            if (i.receiver_id()==null || receivers(num(h,"campus_id")).stream().noneMatch(r->num(r,"id")==i.receiver_id()))
                throw denied();
            return;
        }
        if (num(h,"authorized")==0) throw fail("AUTH_EXPIRED","请患者重新授权。");
        switch (action) {
            case "notify" -> need(num(h,"missing")>0 && (h.get("due_at")==null || num(h,"overdue")==1),
                "没有缺项或尚在补交期内。");
            case "reject" -> {
                need(num(h,"accepted")+num(h,"completed")==0,"已有接收事实，不能整单拒绝。");
                if (nullable(i.reason()).isBlank() || i.reason().length()>300)
                    throw fail("INVALID_INPUT","请填写行政拒绝原因，最多 300 字。");
            }
            case "supplement","accept","confirm" -> {
                if (action.equals("supplement")) need(num(h,"overdue")==0,"已超期，请接收岗人工复核后重新通知。");
                String required=switch(action) {
                    case "supplement" -> "MISSING";
                    case "accept" -> "SUPPLIED";
                    default -> "ACCEPTED";
                };
                var selected=ids(i.item_ids());
                long eligible=rows.stream().filter(r->selected.contains(num(r,"id")) && required.equals(r.get("status"))).count();
                need(eligible==selected.size(),"所选明细不属于本单或状态已变化，请重新核对。");
            }
            default -> throw fail("INVALID_INPUT","不支持的材料操作。");
        }
    }

    public Object preview(Long id,Input i) {
        var p=plan(id,i,false);
        String token=key();
        var first=p.rows().get(0);
        db.update("""
            INSERT INTO qf_service_preview(id,user_id,action,appointment_id,service_id,referral_id,snapshot,version,expires_at)
            VALUES(?,?,'handover',?,?,?,?,?,NOW()+INTERVAL 3 MINUTE)
            """,token,SecurityUtils.getUserId(),first.get("appointment_id"),first.get("service_id"),
            first.get("referral_id"),p.digest(),p.header().get("version"));
        return map("preview_id",token,"expected_version",p.header().get("version"),"action",p.action(),
            "sources",p.rows(),"auth_hours",authHours,"due_hours",dueHours,"rule_version","W6.1",
            "effect","仅办理教学行政材料，不改变挂号、资源和诊疗状态。");
    }

    @Transactional(isolation=Isolation.READ_COMMITTED)
    public Object command(Long id,String action,Input i) {
        if (i.request_id()==null || !i.request_id().matches("[A-Za-z0-9_-]{8,64}") ||
                i.preview_id()==null || i.expected_version()==null || (id!=null && !action.equals(i.action())))
            throw fail("INVALID_INPUT","请先核对操作预览和请求编号。");
        long actor=SecurityUtils.getUserId();
        var receipt=coord.once(actor,i.request_id(),List.of("R10",action,id==null?0:id,i),()->{
            var saved=coord.row("""
                SELECT version,snapshot,IF(used=0 AND expires_at>NOW(),1,0) usable FROM qf_service_preview
                WHERE id=? AND user_id=? AND action='handover' FOR UPDATE
                """,i.preview_id(),actor);
            if (num(saved,"usable")==0) throw fail("PREVIEW_INVALID","预览已失效，请重新预览。");
            if (num(saved,"version")!=i.expected_version()) throw fail("VERSION_CONFLICT","版本过旧，请刷新。");
            if (id!=null) {
                coord.row("SELECT id FROM qf_service_handover WHERE id=? FOR UPDATE",id);
                if (num(visible(id),"version")!=i.expected_version()) throw fail("VERSION_CONFLICT","交接单已更新，请刷新。");
            }
            var p=plan(id,i,true);
            if (!p.digest().equals(saved.get("snapshot"))) throw fail("SOURCE_CHANGED","来源或明细变化，请重新预览。");
            db.update("UPDATE qf_service_preview SET used=1 WHERE id=?",i.preview_id());
            long ho=id==null?create(p.rows(),actor):id;
            if (id!=null) apply(id,action,i,p,actor);
            var h=visible(ho);
            String next=next(h);
            var result=coord.record("HANDOVER",ho,num(p.rows().get(0),"appointment_id"),actor,
                (int)num(h,"version"),action,str(h,"status"),str(h,"handover_no"),next);
            for (String field:List.of("handover_no","total","completed","remaining","missing","accepted"))
                result.put(field,h.get(field));
            return result;
        });
        visible(num(receipt,"business_id"));
        return receipt;
    }

    private long create(List<Map<String,Object>> rows,long actor) {
        var first=rows.get(0);
        db.update("""
            INSERT INTO qf_service_handover(handover_no,patient_id,campus_id,applicant_id,status)
            VALUES(?,?,?,?,'PENDING_AUTH')
            ""","HO"+key(),first.get("patient_id"),first.get("target_campus_id"),actor);
        long id=coord.count("SELECT LAST_INSERT_ID()");
        for (var row:rows) for (String kind:List.of("IDENTITY","APPLICATION","REFERRAL")) {
            db.update("INSERT INTO qf_material_item(handover_id,kind) VALUES(?,?)",id,kind);
            db.update("INSERT INTO qf_handover_source(material_id,arrival_item_id,kind) VALUES(LAST_INSERT_ID(),?,?)",
                row.get("arrival_item_id"),kind);
        }
        return id;
    }

    private void apply(long id,String action,Input i,Plan p,long actor) {
        switch(action) {
            case "authorize","revoke" -> {
                db.update("UPDATE qf_material_authorization SET revoked_at=NOW() WHERE handover_id=? AND active=1",id);
                if (action.equals("authorize")) db.update("""
                    INSERT INTO qf_material_authorization(handover_id,patient_id,receiver_id,valid_to)
                    VALUES(?,?,?,NOW()+INTERVAL ? HOUR)
                    """,id,actor,i.receiver_id(),authHours);
            }
            // The patient's in-app to-do and HANDOVER event commit together. No external delivery.
            case "notify" -> db.update("""
                UPDATE qf_service_handover SET notified_at=NOW(),due_at=NOW()+INTERVAL ? HOUR WHERE id=?
                """,dueHours,id);
            case "reject" -> {
                db.update("UPDATE qf_service_handover SET status='REJECTED',reason=?,closed_at=NOW() WHERE id=?",i.reason(),id);
                db.update("""
                    UPDATE qf_handover_source l JOIN qf_material_item m ON m.id=l.material_id
                    SET l.live=NULL WHERE m.handover_id=?
                    """,id);
            }
            default -> {
                for (var row:p.rows()) {
                    long item=num(row,"id");
                    if (!i.item_ids().contains(item)) continue;
                    switch(action) {
                        case "supplement" -> db.update("""
                            UPDATE qf_material_item SET status='SUPPLIED',summary=?,supplied_at=NOW() WHERE id=?
                            """,SUMMARY.get(row.get("kind")),item);
                        case "accept" -> db.update("""
                            UPDATE qf_material_item SET status='ACCEPTED',accepted_by=?,accepted_at=NOW() WHERE id=?
                            """,actor,item);
                        case "confirm" -> {
                            db.update("UPDATE qf_material_item SET status='COMPLETED',confirmed_by=?,confirmed_at=NOW() WHERE id=?",actor,item);
                            need(db.update("UPDATE qf_handover_source SET settled=1 WHERE material_id=? AND live=1 AND settled=0",
                                item)==1,"来源明细已核销或不可用。");
                        }
                    }
                }
            }
        }
        var h=visible(id);
        String status=state(h);
        db.update("""
            UPDATE qf_service_handover SET version=version+1,status=?,
              closed_at=IF(?='COMPLETED',COALESCE(closed_at,NOW()),closed_at) WHERE id=?
            """,status,status,id);
    }

    private String state(Map<String,Object> h) {
        if ("REJECTED".equals(h.get("status"))) return "REJECTED";
        if (num(h,"remaining")==0) return "COMPLETED";
        if (num(h,"authorized")==0) return "PENDING_AUTH";
        if (num(h,"completed")>0) return "PARTIAL_COMPLETED";
        if (num(h,"accepted")==num(h,"total")) return "ACCEPTED";
        if (num(h,"accepted")>0) return "PARTIAL_ACCEPTED";
        if (num(h,"missing")>0 && h.get("notified_at")!=null) return "NEED_SUPPLEMENT";
        return "PENDING_RECEIVE";
    }

    private String next(Map<String,Object> h) {
        if (Set.of("COMPLETED","REJECTED").contains(h.get("status"))) return "closed";
        if (num(h,"authorized")==0) return "authorize";
        if (num(h,"overdue")==1) return "manual-review";
        if (num(h,"accepted")>0) return "confirm";
        if (num(h,"remaining")>num(h,"missing")) return "accept";
        return h.get("notified_at")==null?"notify":"supplement";
    }
}
