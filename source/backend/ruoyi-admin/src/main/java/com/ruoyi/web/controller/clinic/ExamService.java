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
public class ExamService {
    private final JdbcTemplate db;
    private final CoordinationService coord;
    private final ReferralService referrals;
    private final ReferralAccess access;
    private final ExamResources resources;
    private final int ttl;

    public ExamService(JdbcTemplate db,CoordinationService coord,ReferralService referrals,ReferralAccess access,
                       ExamResources resources,@Value("${qf.exam-hold-seconds:300}") int ttl) {
        this.db=db;
        this.coord=coord;
        this.referrals=referrals;
        this.access=access;
        this.resources=resources;
        if (ttl<1 || ttl>86400) throw new IllegalArgumentException("QF_EXAM_HOLD_SECONDS must be 1..86400");
        this.ttl=ttl;
    }

    public record Input(Long referral_id,String request_no,String item_name,Long exam_id,List<Long> slot_ids,
                        String preview_id,Integer expected_version,String request_id,Boolean shared) {}

    String scope() {
        return "("+access.scope()+")"+(access.role("qf_receiver") ? " AND x.shared=1" : "");
    }

    // All four read surfaces use the same projection and access predicate. No patient identifiers in exports.
    public List<Map<String,Object>> list(boolean history,Long id,Long appointment) {
        return db.queryForList("""
            SELECT x.id,x.request_no,x.item_name,x.version,x.shared,x.created_at,r.referral_no,r.appointment_id,
              r.target_campus_id,c.name campus,r.service_version,a.number appointment_no,
              b.id booking_id,b.booking_no,b.begins,b.ends,b.expires_at,b.confirmed_at,b.version booking_version,
              COALESCE(b.status,'REQUESTED') status,b.preview_id,
              GREATEST(0,TIMESTAMPDIFF(SECOND,NOW(),b.expires_at)) remaining_seconds
            FROM qf_exam_request x JOIN qf_referral_request r ON r.id=x.referral_id
            JOIN qf_appointment a ON a.id=r.appointment_id JOIN qf_campus c ON c.id=r.target_campus_id
            LEFT JOIN qf_resource_bundle b ON b.exam_id=x.id
            """+(history ? " WHERE b.id IS NOT NULL AND " :
                " AND b.id=(SELECT MAX(z.id) FROM qf_resource_bundle z WHERE z.exam_id=x.id) WHERE ")+scope()+
            " AND (? IS NULL OR "+(history?"b":"x")+".id=?) AND (? IS NULL OR r.appointment_id=?) ORDER BY x.id DESC,b.id DESC",
            id,id,appointment,appointment);
    }

    public Map<String,Object> detail(boolean history,long id) {
        var row=list(history,id,null).stream().findFirst().orElseThrow(ExamService::denied);
        if (row.get("booking_id")!=null) row.put("items",db.queryForList("""
            SELECT i.kind,i.slot_id,e.name FROM qf_resource_bundle_item i
            JOIN qf_resource_slot s ON s.id=i.slot_id JOIN qf_exam_resource e ON e.id=s.resource_id
            WHERE i.bundle_id=? ORDER BY i.kind
            """,row.get("booking_id")));
        return row;
    }

    private static ClinicService.Failure denied() {
        return fail("NO_PERMISSION","没有该检查申请的院区或患者授权。");
    }

    private void operator() {
        if (!access.role("qf_desk") && !access.role("qf_patient")) throw denied();
    }

    private Map<String,Object> exam(Long id,boolean lock) {
        if (lock) coord.row("SELECT id FROM qf_exam_request WHERE id=? FOR UPDATE",id);
        return db.queryForList("""
            SELECT r.*,x.id exam_id,x.version exam_version,x.item_name FROM qf_exam_request x
            JOIN qf_referral_request r ON x.referral_id=r.id WHERE r.status='ACCEPTED' AND x.id=? AND
            """+scope(),id).stream().findFirst().orElseThrow(ExamService::denied);
    }

    public Object options(long id) {
        operator();
        var x=exam(id,false);
        return resources.slots(num(x,"target_campus_id"));
    }

    @Transactional(isolation=Isolation.READ_COMMITTED)
    public Object command(String action,long id,Input i) {
        long actor=SecurityUtils.getUserId();
        if (i.request_id()==null || !i.request_id().matches("[A-Za-z0-9_-]{8,64}"))
            throw fail("INVALID_INPUT","需要有效请求号。");
        switch(action) {
            case "register" -> access.requireRole("qf_desk");
            case "share","confirm" -> access.requireRole("qf_patient");
            default -> operator();
        }
        return coord.once(actor,i.request_id(),List.of("R07",action,id,i),()->switch(action) {
            case "register" -> register(actor,i);
            case "share" -> share(actor,id,i);
            case "hold" -> hold(actor,i);
            case "confirm","release" -> finish(actor,id,action,i);
            default -> throw fail("INVALID_INPUT","操作无效。");
        });
    }

    private Map<String,Object> register(long actor,Input i) {
        if (i.request_no()==null || !i.request_no().matches("[A-Za-z0-9_-]{1,40}") ||
            i.item_name()==null || i.item_name().isBlank() || i.item_name().length()>80)
            throw fail("INVALID_INPUT","请提供人工申请号（字母、数字、下划线或短横线）和申请项目。");
        var r=db.queryForList("SELECT r.* FROM qf_referral_request r WHERE r.id=? AND "+access.scope()+
            " FOR UPDATE",i.referral_id()).stream().findFirst().orElseThrow(ExamService::denied);
        need("ACCEPTED".equals(r.get("status")),"仅可登记已接收的转介。");
        referrals.examSource(r,true);
        var papers=db.queryForList("SELECT * FROM qf_exam_intake WHERE request_no=?",i.request_no());
        if (!papers.isEmpty()) {
            var paper=papers.get(0);
            need(num(paper,"appointment_id")==num(r,"appointment_id") && num(paper,"service_id")==num(r,"service_id")
                && paper.get("item_name").equals(i.item_name().trim()),"人工申请与原挂号、服务或项目不一致。");
        }
        db.update("INSERT INTO qf_exam_request(request_no,referral_id,item_name,created_by) VALUES(?,?,?,?)",
            i.request_no(),i.referral_id(),i.item_name().trim(),actor);
        long id=coord.count("SELECT id FROM qf_exam_request WHERE request_no=?",i.request_no());
        return coord.record("EXAM_REQUEST",id,num(r,"appointment_id"),actor,1,"register","REQUESTED",i.request_no(),"preview");
    }

    private Map<String,Object> share(long actor,long id,Input i) {
        var x=exam(id,true);
        if (num(x,"patient_id")!=actor || i.shared()==null) throw denied();
        checkVersion(num(x,"exam_version"),i.expected_version());
        db.update("UPDATE qf_exam_request SET shared=?,version=version+1 WHERE id=?",i.shared(),id);
        return coord.record("EXAM_REQUEST",id,num(x,"appointment_id"),actor,i.expected_version()+1,
            "share",i.shared()?"SHARED":"PRIVATE","检查行政摘要","view");
    }

    private static void checkVersion(long version,Integer expected) {
        if (expected==null || version!=expected) throw fail("VERSION_CONFLICT","记录已更新，请重新读取。");
    }

    private static ClinicService.Failure incomplete() {
        return fail("RESOURCE_INCOMPLETE","设备、场地、人员必须在同一院区和时段全部可用，整组未保留。");
    }

    static List<Long> ordered(List<Long> ids) {
        if (ids==null || ids.size()!=3 || ids.stream().anyMatch(Objects::isNull) || new HashSet<>(ids).size()!=3) throw incomplete();
        return ids.stream().sorted().toList();
    }

    private List<Map<String,Object>> selection(Map<String,Object> x,List<Long> ids,boolean lock) {
        List<Map<String,Object>> rows=new ArrayList<>();
        Set<String> kinds=new HashSet<>();
        for (long id:ordered(ids)) {
            var result=db.queryForList("""
                SELECT s.id,s.begins,s.ends,s.version,e.version resource_version,e.kind,e.name
                FROM qf_resource_slot s JOIN qf_exam_resource e ON e.id=s.resource_id
                WHERE s.id=? AND e.campus_id=? AND e.active AND s.active AND s.begins>NOW()
                  AND s.held+s.booked<s.capacity
                """+(lock?" FOR UPDATE":""),id,x.get("target_campus_id"));
            if (result.isEmpty()) throw incomplete();
            var row=result.get(0);
            if (!rows.isEmpty() && (!row.get("begins").equals(rows.get(0).get("begins"))
                || !row.get("ends").equals(rows.get(0).get("ends")))) throw incomplete();
            kinds.add(str(row,"kind"));
            rows.add(row);
        }
        if (!kinds.equals(ExamResources.REQUIRED)) throw incomplete();
        return rows;
    }

    void checkTime(Map<String,Object> x,LocalDateTime start,LocalDateTime end,long exclude) {
        if (coord.count("""
            SELECT COUNT(*) FROM qf_service_window WHERE service_id=? AND active AND begins<=TIME(?) AND ends>=TIME(?)
            """,x.get("service_id"),start,end)==0) throw fail("OUTSIDE_WINDOW","不在服务受理时段内。");
        if (coord.count("""
            SELECT COUNT(*) FROM qf_appointment a JOIN qf_schedule s ON s.id=a.schedule_id
            WHERE a.patient_id=? AND a.status='BOOKED' AND TIMESTAMP(s.visit_date,s.begins)<?
              AND TIMESTAMP(s.visit_date,s.ends)>?
            """,x.get("patient_id"),end,start)>0 || coord.count("""
            SELECT COUNT(*) FROM qf_resource_bundle b JOIN qf_exam_request x ON x.id=b.exam_id
            JOIN qf_referral_request r ON r.id=x.referral_id
            WHERE r.patient_id=? AND b.live=1 AND b.id<>? AND b.begins<? AND b.ends>?
            """,x.get("patient_id"),exclude,end,start)>0)
            throw fail("TIME_CONFLICT","时段与已有门诊或检查预约冲突。");
    }

    private Map<String,Object> snapshot(List<Map<String,Object>> slots) {
        var versions=new LinkedHashMap<String,Object>();
        for (var s:slots) versions.put(str(s,"id"),s.get("version")+"/"+s.get("resource_version"));
        return versions;
    }

    @Transactional(isolation=Isolation.READ_COMMITTED)
    public Object preview(Input i) {
        operator();
        var x=exam(i.exam_id(),false);
        referrals.examSource(x,false);
        checkFree(i.exam_id());
        var rows=selection(x,i.slot_ids(),false);
        checkTime(x,time(rows.get(0).get("begins")),time(rows.get(0).get("ends")),0);
        String token=key();
        db.update("""
            INSERT INTO qf_exam_preview VALUES(?,?,?,?,?,DATE_ADD(NOW(),INTERVAL 3 MINUTE))
            """,token,i.exam_id(),SecurityUtils.getUserId(),x.get("exam_version"),coord.encode(snapshot(rows)));
        return map("preview_id",token,"expected_version",x.get("exam_version"),"items",rows,"hold_seconds",ttl,
            "appointment_id",x.get("appointment_id"),"service_version",x.get("service_version"),"item_name",x.get("item_name"));
    }

    private void checkFree(long exam) {
        need(coord.count("SELECT COUNT(*) FROM qf_resource_bundle WHERE exam_id=? AND live=1",exam)==0,
            "此申请已有保留或已确认预约，请刷新。");
    }

    private Map<String,Object> hold(long actor,Input i) {
        var p=coord.row("SELECT * FROM qf_exam_preview WHERE id=? AND actor_id=?",i.preview_id(),actor);
        long exam=num(p,"exam_id");
        var x=exam(exam,true);
        checkVersion(num(p,"exam_version"),i.expected_version());
        checkVersion(num(x,"exam_version"),i.expected_version());
        checkFree(exam);
        referrals.examSource(x,true);
        var versions=coord.decode(p.get("slot_snapshot"));
        var slots=selection(x,versions.keySet().stream().map(Long::valueOf).toList(),true);
        if (!snapshot(slots).equals(versions)) throw fail("PREVIEW_CHANGED","资源配置已变更，请重新预览。");
        LocalDateTime start=time(slots.get(0).get("begins")),end=time(slots.get(0).get("ends"));
        checkTime(x,start,end,0);
        if (coord.count("SELECT COUNT(*) FROM qf_exam_preview WHERE id=? AND expires_at>NOW()",i.preview_id())==0)
            throw fail("PREVIEW_EXPIRED","预览已失效，请重新选择。");
        String no="EB"+key();
        db.update("""
            INSERT INTO qf_resource_bundle(booking_no,exam_id,preview_id,holder_id,begins,ends,expires_at,status)
            VALUES(?,?,?,?,?,?,LEAST(?,TIMESTAMPADD(SECOND,?,NOW())),'HELD')
            """,no,exam,i.preview_id(),actor,start,end,start,ttl);
        long id=coord.count("SELECT id FROM qf_resource_bundle WHERE booking_no=?",no);
        for (var slot:slots) {
            if (db.update("UPDATE qf_resource_slot SET held=held+1 WHERE id=? AND active AND held+booked<capacity AND begins>NOW()",
                slot.get("id"))!=1) throw incomplete();
            db.update("INSERT INTO qf_resource_bundle_item VALUES(?,?,?)",id,slot.get("id"),slot.get("kind"));
        }
        db.update("UPDATE qf_exam_request SET version=version+1 WHERE id=?",exam);
        var receipt=coord.record("EXAM_BOOKING",id,num(x,"appointment_id"),actor,1,"hold","HELD",no,"confirm");
        receipt.put("booking_no",no);
        receipt.put("expires_at",str(coord.row("SELECT expires_at FROM qf_resource_bundle WHERE id=?",id),"expires_at"));
        return receipt;
    }

    // Expiration, confirmation and release serialize on the same bundle, then its slots in ascending order.
    private Map<String,Object> finish(long actor,long id,String action,Input i) {
        long exam=num(coord.row("SELECT exam_id FROM qf_resource_bundle WHERE id=?",id),"exam_id");
        var x=exam(exam,true);
        boolean confirm=action.equals("confirm");
        if (confirm && num(x,"patient_id")!=actor) throw denied();
        var b=coord.row("SELECT * FROM qf_resource_bundle WHERE id=? FOR UPDATE",id);
        if ("EXPIRED".equals(b.get("status"))) throw fail("HOLD_EXPIRED","保留已过期，请重新选择时段。");
        checkVersion(num(b,"version"),i.expected_version());
        need(b.get("preview_id").equals(i.preview_id()) && "HELD".equals(b.get("status")),"保留已结束或预览不匹配。");
        if (confirm) {
            referrals.examSource(x,true);
            checkTime(x,time(b.get("begins")),time(b.get("ends")),id);
        }
        return settle(b,actor,num(x,"appointment_id"),confirm?"CONFIRMED":"RELEASED",action);
    }

    private Map<String,Object> settle(Map<String,Object> b,long actor,long source,String status,String action) {
        long id=num(b,"id");
        boolean confirm=status.equals("CONFIRMED");
        var slots=db.queryForList("SELECT slot_id FROM qf_resource_bundle_item WHERE bundle_id=? ORDER BY slot_id",Long.class,id);
        need(slots.size()==3,"组合明细异常，请联系前台。");
        for (long slot:slots) {
            need(db.update("UPDATE qf_resource_slot SET held=held-1,booked=booked+? WHERE id=? AND held>0",
                confirm?1:0,slot)==1,"库存异常，整组操作已回滚。");
        }
        int changed=db.update("""
            UPDATE qf_resource_bundle SET status=?,version=version+1,confirmed_at=IF(?='CONFIRMED',NOW(),NULL)
            WHERE id=? AND status='HELD' AND (?='EXPIRED' OR expires_at>NOW())
            """,status,status,id,status);
        if (changed!=1) throw fail("HOLD_EXPIRED","保留已到期，请刷新后重新预览。");
        var receipt=coord.record("EXAM_BOOKING",id,source,actor,2,action,status,str(b,"booking_no"),confirm?"arrival":"preview");
        receipt.put("booking_no",b.get("booking_no"));
        return receipt;
    }

    @Transactional(isolation=Isolation.READ_COMMITTED)
    public void expire(long id) {
        var rows=db.queryForList("SELECT * FROM qf_resource_bundle WHERE id=? AND status='HELD' AND expires_at<=NOW() FOR UPDATE",id);
        if (rows.isEmpty()) return;
        var b=rows.get(0);
        long source=coord.count("""
            SELECT r.appointment_id FROM qf_exam_request x JOIN qf_referral_request r ON x.referral_id=r.id WHERE x.id=?
            """,b.get("exam_id"));
        settle(b,0,source,"EXPIRED","expire");
    }
}
