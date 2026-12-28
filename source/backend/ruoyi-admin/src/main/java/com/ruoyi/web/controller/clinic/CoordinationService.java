package com.ruoyi.web.controller.clinic;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.ruoyi.common.utils.SecurityUtils;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.sql.Timestamp;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.ZoneId;
import java.util.HexFormat;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.function.Supplier;

@Service
public class CoordinationService {
    static final ZoneId ZONE = ZoneId.of("Asia/Shanghai");
    static final Map<String,String> CHANGE_EDGES = Map.of("freeze", "DRAFT", "start", "FROZEN", "finish", "IN_PROGRESS");
    static final Map<String,List<String>> CASE_EDGES = Map.of(
        "contact", List.of("WAIT_CONTACT"), "handoff", List.of("WAIT_CONTACT", "WAIT_CONFIRM"),
        "manual-close", List.of("MANUAL_PENDING"));
    private static final String CASE = """
        SELECT c.*, a.number old_number,a.patient_id,a.schedule_id old_schedule,a.dept_id, a.status old_status,
          n.number new_number,n.schedule_id new_schedule,sc.status change_status,sc.reason,d.name department,
          COALESCE(v.state,'UNRECORDED') visit_state, TIMESTAMP(old.visit_date,old.begins) old_start
        FROM qf_rebook_case c JOIN qf_schedule_change sc ON sc.id=c.change_id
        JOIN qf_appointment a ON a.id=c.old_id JOIN qf_schedule old ON old.id=a.schedule_id
        JOIN qf_department d ON d.id=a.dept_id LEFT JOIN qf_appointment n ON n.id=c.new_id
        LEFT JOIN qf_visit_followup v ON v.appointment_id=a.id
        """;
    private static final String SLOT = """
        SELECT s.id,s.active,s.remaining,s.fee,d.dept_id,d.name doctor,p.name department,
          DATE_FORMAT(s.visit_date,'%Y-%m-%d') date,TIME_FORMAT(s.begins,'%H:%i') start,
          TIME_FORMAT(s.ends,'%H:%i') end,TIMESTAMP(s.visit_date,s.begins) starts_at
        FROM qf_schedule s JOIN qf_doctor d ON d.id=s.doctor_id JOIN qf_department p ON p.id=d.dept_id
        """;
    final JdbcTemplate db;
    final ObjectMapper json;
    private final ClinicService clinic;
    final String ruleVersion;
    private final int ttl;

    public CoordinationService(JdbcTemplate db,ObjectMapper json,ClinicService clinic,
            @Value("${qf.coordination.rule-version:OCMS-2026-12-V3}") String ruleVersion,
            @Value("${qf.confirmation-seconds:180}") int ttl) {
        this.db=db; this.json=json; this.clinic=clinic; this.ruleVersion=ruleVersion; this.ttl=ttl;
    }

    public record Command(String action, Long business_id, Integer expected_version, String request_id,
                          Long target_id, String note, String session_id, String preview_id) {}

    @Transactional(isolation=Isolation.READ_COMMITTED)
    public Map<String,Object> command(Command input) {
        validate(input);
        String action=input.action();
        switch (action) {
            case "draft","freeze","start","contact","finish","visit","batch-open","batch-submit" -> require("qf_desk");
            case "approve","manual-close","batch-review","batch-stop" -> require("qf_reviewer");
            case "preview","confirm","void" -> requirePatient();
            case "handoff" -> { if (!staff("qf_desk")) requirePatient(); }
            default -> throw fail("INVALID_ACTION","此动作不可用。");
        }
        long actor=SecurityUtils.getUserId();
        return once(actor,input.request_id(),input,() -> switch(action) {
            case "draft","approve","freeze","start","finish" -> change(actor,input);
            case "contact","handoff","manual-close" -> disposition(actor,input);
            case "preview" -> preview(actor,input);
            case "confirm" -> confirm(actor,input);
            case "void" -> voidPreview(actor,input);
            case "visit" -> visit(actor,input);
            default -> batch(actor,input);
        });
    }

    void validate(Command input) {
        if (input.action()==null || input.business_id()==null || input.business_id()<1 ||
                input.expected_version()==null || input.expected_version()<0 ||
                input.request_id()==null || !input.request_id().matches("[A-Za-z0-9_-]{8,64}") ||
                (input.note()!=null && input.note().length()>350)) throw fail("INVALID_INPUT","请核对业务编号、版本、请求编号和备注。");
    }

    Map<String,Object> once(long actor,String request,Object payload,Supplier<Map<String,Object>> action) {
        String digest;
        try {
            digest=HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256")
                .digest(encode(payload).getBytes(StandardCharsets.UTF_8)));
        } catch (Exception e) { throw new IllegalStateException(e); }
        db.update("INSERT IGNORE INTO qf_coord_request(actor_id,request_id,fingerprint) VALUES(?,?,?)",actor,request,digest);
        var stored=row("SELECT fingerprint,result FROM qf_coord_request WHERE actor_id=? AND request_id=? FOR UPDATE",actor,request);
        if (!digest.equals(stored.get("fingerprint"))) throw fail("REQUEST_CONFLICT","原请求编号已用于其他参数。");
        if (stored.get("result")!=null) return decode(stored.get("result"));
        var result=action.get();
        db.update("UPDATE qf_coord_request SET result=? WHERE actor_id=? AND request_id=?",encode(result),actor,request);
        return result;
    }

    private Map<String,Object> change(long actor,Command i) {
        if ("draft".equals(i.action())) {
            String note=note(i);
            var s=row(SLOT+" WHERE s.id=?",i.business_id());
            lockSchedule(i.business_id());
            if (!Boolean.TRUE.equals(s.get("active")) || !now().isBefore(time(s.get("starts_at"))))
                throw fail("STATE_CONFLICT","仅可以为开诊前的有效排班申请停诊。");
            if (count("SELECT COUNT(*) FROM qf_schedule_change WHERE schedule_id=?",i.business_id())>0)
                throw fail("STATE_CONFLICT","此排班已有变更单。");
            db.update("INSERT INTO qf_schedule_change(schedule_id,reason,owner_id) VALUES(?,?,?)",i.business_id(),note,actor);
            long id=num(row("SELECT id FROM qf_schedule_change WHERE schedule_id=?",i.business_id()),"id");
            return record("CHANGE",id,i.business_id(),actor,1,"draft","DRAFT",note,"approve");
        }
        var c=row("SELECT * FROM qf_schedule_change WHERE id=? FOR UPDATE",i.business_id());
        version(c,i.expected_version());
        String status=str(c,"status");
        int v=i.expected_version()+1;
        long schedule=num(c,"schedule_id");
        if ("approve".equals(i.action())) {
            need("DRAFT".equals(status) && c.get("approved_by")==null,"变更单不在可复核阶段。");
            need(num(c,"owner_id")!=actor,"申请人不能复核自己的变更单。");
            db.update("UPDATE qf_schedule_change SET approved_by=?,version=? WHERE id=?",actor,v,i.business_id());
            return record("CHANGE",i.business_id(),schedule,actor,v,"approve",status,note(i),"freeze");
        }
        need(status.equals(CHANGE_EDGES.get(i.action())),"变更单当前阶段不允许此动作。");
        String next;
        switch(i.action()) {
            case "freeze" -> {
                need(c.get("approved_by")!=null,"冻结前需要独立审核。");
                lockSchedule(schedule);
                need(db.update("UPDATE qf_schedule SET active=0 WHERE id=? AND active=1",schedule)==1,"排班已停止。");
                db.update("""
                    INSERT INTO qf_rebook_case(change_id,old_id,owner_id)
                    SELECT ?,id,? FROM qf_appointment WHERE schedule_id=? AND status='BOOKED'
                    """,i.business_id(),actor,schedule);
                for (var item:db.queryForList("SELECT id,old_id FROM qf_rebook_case WHERE change_id=?",i.business_id())) {
                    long id=num(item,"id"), old=num(item,"old_id");
                    var ev=record("CASE",id,old,actor,1,"impacted","WAIT_CONTACT","停诊冻结，原预约待处理。","contact");
                    notice(id,old,1,"STOP",str(ev,"trace_id"));
                }
                next="FROZEN";
            }
            case "start" -> next="IN_PROGRESS";
            default -> {
                need(count("SELECT COUNT(*) FROM qf_rebook_case WHERE change_id=? AND status NOT IN ('REBOOKED','MANUAL_CLOSED')",i.business_id())==0,
                    "仍有未结案预约。");
                next="COMPLETED";
            }
        }
        db.update("UPDATE qf_schedule_change SET status=?,version=? WHERE id=?",next,v,i.business_id());
        return record("CHANGE",i.business_id(),schedule,actor,v,i.action(),next,nullable(i.note()),
            "FROZEN".equals(next)?"start":("COMPLETED".equals(next)?"lookup":"contact"));
    }

    private Map<String,Object> disposition(long actor,Command i) {
        var c=lockedCase(i.business_id());
        version(c,i.expected_version());
        if (!staff("qf_desk") && !staff("qf_reviewer")) own(c,actor);
        need("IN_PROGRESS".equals(str(c,"change_status")),"停诊变更尚未进入处理阶段。");
        need(CASE_EDGES.get(i.action()).contains(str(c,"status")),"预约处置当前阶段不允许此动作。");
        String note=note(i);
        String state=switch(i.action()){case "contact" -> "WAIT_CONFIRM";case "handoff" -> "MANUAL_PENDING";default -> "MANUAL_CLOSED";};
        if ("manual-close".equals(i.action())) need(num(c,"owner_id")!=actor,"办理人不能复核自己的人工结案。");
        int v=i.expected_version()+1;
        db.update("UPDATE qf_rebook_case SET status=?,note=?,version=?,owner_id=? WHERE id=?",state,note,v,
            "contact".equals(i.action())||staff("qf_desk")?actor:num(c,"owner_id"),i.business_id());
        return record("CASE",i.business_id(),num(c,"old_id"),actor,v,i.action(),state,note,
            "WAIT_CONFIRM".equals(state)?"preview":("MANUAL_PENDING".equals(state)?"manual-close":"lookup"));
    }

    private Map<String,Object> preview(long actor,Command i) {
        session(i);
        if (i.target_id()==null || i.target_id()<1) throw fail("INVALID_INPUT","请先指定替代排班。");
        clinic.lockPatient(actor);
        var c=caseRow(i.business_id());
        own(c,actor);
        version(c,i.expected_version());
        var snap=snapshot(c,i.target_id());
        String token=key();
        LocalDateTime expires=now().plusSeconds(ttl).withNano(0);
        db.update("UPDATE qf_rebook_preview SET status='VOID' WHERE user_id=? AND session_id=? AND status='PENDING'",actor,i.session_id());
        db.update("""
            INSERT INTO qf_rebook_preview(id,case_id,user_id,session_id,target_id,case_version,rule_version,snapshot,expires_at)
             VALUES(?,?,?,?,?,?,?,?,?)
            """,token,i.business_id(),actor,i.session_id(),i.target_id(),i.expected_version(),ruleVersion,encode(snap),expires);
        var ev=record("CASE",i.business_id(),num(c,"old_id"),actor,i.expected_version(),"preview",str(c,"status"),"生成差异预览。","confirm");
        snap.putAll(map("business_id",i.business_id(),"version",i.expected_version(),"rule_version",ruleVersion,"preview_id",token,
            "expires_at",expires.atZone(ZONE).toOffsetDateTime().toString(),"trace_id",ev.get("trace_id"),"next_action","confirm",
            "allowed_actions",List.of("confirm","void")));
        return snap;
    }

    private Map<String,Object> confirm(long actor,Command i) {
        session(i);
        if (i.preview_id()==null || !i.preview_id().matches("[a-f0-9]{32}")) throw fail("PREVIEW_EXPIRED","需要有效的本人预览。");
        clinic.lockPatient(actor);
        var list=db.queryForList("SELECT * FROM qf_rebook_preview WHERE id=? AND user_id=? AND session_id=? AND case_id=? FOR UPDATE",
            i.preview_id(),actor,i.session_id(),i.business_id());
        if (list.isEmpty()) throw fail("NO_PERMISSION","只能确认本账号同一会话的预览。");
        var p=list.get(0);
        if (num(p,"case_version")!=i.expected_version()) throw fail("STATE_CONFLICT","确认版本和预览不同。");
        if ("USED".equals(str(p,"status"))) return decode(p.get("result"));
        if (!"PENDING".equals(str(p,"status")) || !now().isBefore(time(p.get("expires_at"))))
            throw fail("PREVIEW_EXPIRED","预览已失效，请重新查询并确认。");
        if (!ruleVersion.equals(str(p,"rule_version"))) throw fail("RULE_CHANGED","规则版本已变化，请重新生成预览。");
        var first=caseRow(i.business_id());
        long oldSchedule=num(first,"old_schedule"), target=num(p,"target_id");
        lockSchedule(Math.min(oldSchedule,target));
        lockSchedule(Math.max(oldSchedule,target));
        var c=lockedCase(i.business_id());
        own(c,actor);
        version(c,i.expected_version());
        var snap=snapshot(c,target);
        if (!json.valueToTree(decode(encode(snap))).equals(json.valueToTree(decode(p.get("snapshot")))))
            throw fail("RULE_CHANGED","时间、医生或费用快照变化，请重新生成预览。");
        var after=decode(encode(snap.get("after")));
        clinic.cancel(actor,num(c,"old_id"),oldSchedule);
        var receipt=clinic.create(actor,target,after);
        int v=i.expected_version()+1;
        db.update("UPDATE qf_rebook_case SET new_id=?,status='REBOOKED',version=? WHERE id=?",num(receipt,"id"),v,i.business_id());
        var result=record("CASE",i.business_id(),num(c,"old_id"),actor,v,"confirm","REBOOKED","原预约已释放，新预约已生效。","lookup");
        result.putAll(map("receipt",receipt,"before",snap.get("before"),"after",after));
        notice(i.business_id(),num(c,"old_id"),v,"REBOOK",str(result,"trace_id"));
        db.update("UPDATE qf_rebook_preview SET status='USED',result=? WHERE id=?",encode(result),i.preview_id());
        return result;
    }

    private Map<String,Object> voidPreview(long actor,Command i) {
        session(i);
        own(caseRow(i.business_id()),actor);
        db.update("UPDATE qf_rebook_preview SET status='VOID' WHERE user_id=? AND session_id=? AND case_id=? AND status='PENDING'",
            actor,i.session_id(),i.business_id());
        return map("business_id",i.business_id(),"status","VOID","version",i.expected_version(),"next_action","lookup");
    }

    private Map<String,Object> snapshot(Map<String,Object> c,long target) {
        need("IN_PROGRESS".equals(str(c,"change_status")) && "WAIT_CONFIRM".equals(str(c,"status"))
            && "BOOKED".equals(str(c,"old_status")),"当前状态不可确认改约，请查询进度。");
        need(!"CHECKED_IN".equals(str(c,"visit_state")) && !"NO_SHOW".equals(str(c,"visit_state")),"该预约已有履约结果，请联系前台。");
        if (!now().isBefore(rebookDeadline(c)))
            throw fail("CANCELLATION_CUTOFF","距原就诊不超过两小时，请由前台人工处置。");
        var old=row(SLOT+" WHERE s.id=?",num(c,"old_schedule"));
        var next=row(SLOT+" WHERE s.id=?",target);
        need(num(next,"dept_id")==num(c,"dept_id") && target!=num(c,"old_schedule"),"替代场次须为同科室的其他场次。");
        need(Boolean.TRUE.equals(next.get("active")) && now().isBefore(time(next.get("starts_at"))),"替代排班已停止。");
        if (num(next,"remaining")<1) throw fail("NO_CAPACITY","替代号源已被占用，原预约保留。");
        var before=slot(old);
        before.put("number",c.get("old_number"));
        return map("before",before,"after",slot(next));
    }

    private static Map<String,Object> slot(Map<String,Object> s) {
        return map("scheduleId",s.get("id"),"doctor",s.get("doctor"),"department",s.get("department"),
            "date",s.get("date"),"start",s.get("start"),"end",s.get("end"),"fee",s.get("fee"));
    }

    private Map<String,Object> visit(long actor,Command i) {
        long a=i.business_id();
        var booked=row("""
            SELECT a.status,TIMESTAMP(s.visit_date,s.begins) start_at,TIMESTAMP(s.visit_date,s.ends) end_at
            FROM qf_appointment a JOIN qf_schedule s ON s.id=a.schedule_id WHERE a.id=?
            """,a);
        long sid=num(row("SELECT schedule_id FROM qf_appointment WHERE id=?",a),"schedule_id");
        lockSchedule(sid);
        need("BOOKED".equals(str(row("SELECT status FROM qf_appointment WHERE id=? FOR UPDATE",a),"status")),"仅有效预约可登记履约。");
        need(count("SELECT COUNT(*) FROM qf_rebook_case WHERE old_id=?",a)==0,"停诊原预约请走改约处置。");
        db.update("INSERT IGNORE INTO qf_visit_followup(appointment_id) VALUES(?)",a);
        var v=row("SELECT * FROM qf_visit_followup WHERE appointment_id=? FOR UPDATE",a);
        String desired=note(i);
        if (!List.of("CHECKED_IN","NO_SHOW").contains(desired)) throw fail("INVALID_INPUT","请选择签到或未到诊。");
        if (desired.equals(str(v,"state"))) return map("business_id",a,"status",desired,"version",v.get("version"),"next_action","lookup");
        version(v,i.expected_version());
        need("UNRECORDED".equals(str(v,"state")),"签到与未到诊互斥。");
        if ("CHECKED_IN".equals(desired))
            need(!now().isBefore(time(booked.get("start_at")).minusHours(1)) && now().isBefore(time(booked.get("end_at"))),"当前不在签到窗口。");
        else need(!now().isBefore(time(booked.get("end_at"))),"就诊时段结束后才可登记未到诊。");
        db.update("UPDATE qf_visit_followup SET state=?,owner_id=?,version=version+1 WHERE appointment_id=?",desired,actor,a);
        return record("VISIT",a,a,actor,i.expected_version()+1,"visit",desired,"行政履约登记。","lookup");
    }

    private Map<String,Object> batch(long actor,Command i) {
        if ("batch-open".equals(i.action())) {
            LocalDate today=now().toLocalDate();
            var batch=row("SELECT expires,quantity FROM qf_batch WHERE id=? FOR UPDATE",i.business_id());
            LocalDate cycle=LocalDate.parse(batch.get("expires").toString());
            need(!cycle.isBefore(today) && !cycle.isAfter(today.plusDays(30)) && num(batch,"quantity")>0,"批次不在30天临期范围。");
            need(count("SELECT COUNT(*) FROM qf_batch_action WHERE batch_id=? AND cycle=?",i.business_id(),cycle)==0,"同一周期已有任务。");
            db.update("INSERT INTO qf_batch_action(batch_id,cycle,owner_id,review_date,note) VALUES(?,?,?,?,?)",
                i.business_id(),cycle,actor,today.plusDays(1).isAfter(cycle)?cycle:today.plusDays(1),note(i));
            long id=num(row("SELECT id FROM qf_batch_action WHERE batch_id=? AND cycle=?",i.business_id(),cycle),"id");
            return record("BATCH",id,i.business_id(),actor,1,"batch-open","OPEN",note(i),"batch-submit");
        }
        var b=row("SELECT * FROM qf_batch_action WHERE id=? FOR UPDATE",i.business_id());
        version(b,i.expected_version());
        boolean submit="batch-submit".equals(i.action());
        need((submit?"OPEN":"SUBMITTED").equals(str(b,"status")),"该临期任务状态不能推进。");
        need(submit?num(b,"owner_id")==actor:num(b,"owner_id")!=actor,"办理与复核岗位必须独立。");
        if (!submit) {
            var source=row("SELECT expires FROM qf_batch WHERE id=?",num(b,"batch_id"));
            need(source.get("expires").toString().equals(b.get("cycle").toString()),"批次有效期已调整，请按新周期建单。");
        }
        String state=submit?"SUBMITTED":("batch-stop".equals(i.action())?"DISABLED":"CLOSED");
        db.update("UPDATE qf_batch_action SET status=?,version=version+1,reviewer_id=?,note=? WHERE id=?",
            state,submit?null:actor,note(i),i.business_id());
        return record("BATCH",i.business_id(),num(b,"batch_id"),actor,i.expected_version()+1,i.action(),state,note(i),submit?"batch-review":"lookup");
    }

    private static LocalDateTime rebookDeadline(Map<String,Object> item) {
        return time(item.get("old_start")).minusHours(2);
    }

    private List<Map<String,Object>> staffCases() {
        var cases=db.queryForList("""
            SELECT x.*, (SELECT t.status FROM qf_notice_task t
              WHERE t.business_id=x.id AND t.business_version=x.version
                AND t.status IN ('RETRY','UNKNOWN','ESCALATED')
              ORDER BY t.id DESC LIMIT 1) notice_alert
            FROM (
            """ + CASE + " ORDER BY c.id DESC LIMIT 100) x ORDER BY x.id DESC");
        var current=now();
        for (var item:cases) {
            if (List.of("REBOOKED","MANUAL_CLOSED").contains(item.get("status"))) continue;
            var deadline=rebookDeadline(item);
            item.put("rebook_deadline",deadline.toString().replace('T',' '));
            item.put("overdue",!current.isBefore(deadline));
        }
        return cases;
    }

    public Object dashboard() {
        long actor=SecurityUtils.getUserId();
        if (SecurityUtils.hasRole("qf_patient") && !staff("qf_desk") && !staff("qf_reviewer")) {
            return map("cases",db.queryForList(CASE+" WHERE a.patient_id=? ORDER BY c.id DESC LIMIT 100",actor));
        }
        if (!staff("qf_desk") && !staff("qf_reviewer")) {
            require("qf_doctor");
            return map("visits",db.queryForList(visitList()+" WHERE d.account_id=? ORDER BY a.id DESC LIMIT 100",actor));
        }
        return map("changes",db.queryForList("""
            SELECT c.*, d.name doctor, s.visit_date, s.begins,
            (SELECT COUNT(*) FROM qf_rebook_case x WHERE x.change_id=c.id) affected
            FROM qf_schedule_change c JOIN qf_schedule s ON s.id=c.schedule_id JOIN qf_doctor d ON d.id=s.doctor_id
            ORDER BY c.id DESC LIMIT 100
            """),"schedules",clinic.schedules(null,null,null,true),"cases",staffCases(),
            "visits",db.queryForList(visitList()+" ORDER BY a.id DESC LIMIT 100"),"batches",clinic.batches(true),
            "batch_actions",db.queryForList("SELECT a.*,b.lot FROM qf_batch_action a JOIN qf_batch b ON b.id=a.batch_id ORDER BY a.id DESC LIMIT 100"));
    }

    private String visitList() {
        return """
          SELECT a.id,a.number,a.status,a.visit_date,d.name doctor,s.begins,s.ends,
          COALESCE(v.version,1) version,COALESCE(v.state,'UNRECORDED') visit_state
          FROM qf_appointment a JOIN qf_schedule s ON s.id=a.schedule_id JOIN qf_doctor d ON d.id=s.doctor_id
          LEFT JOIN qf_visit_followup v ON v.appointment_id=a.id
          """;
    }

    public Map<String,Object> impact(long change) {
        if (!staff("qf_desk") && !staff("qf_reviewer")) throw fail("NO_PERMISSION","受影响名单仅向授权工作人员开放。");
        var c=row("SELECT * FROM qf_schedule_change WHERE id=?",change);
        var cases=db.queryForList(CASE+" WHERE c.change_id=? ORDER BY c.id",change);
        long sid=num(c,"schedule_id");
        var active=db.queryForList("""
            SELECT id,number,status FROM qf_appointment WHERE schedule_id=? AND status='BOOKED' ORDER BY id
            """,sid);
        return map("change",c,"cases",cases,"affected_before_freeze",active,"alternatives",alternatives(sid),
            "events",timeline("CHANGE",change));
    }

    public Map<String,Object> caseDetail(long id) {
        var c=caseRow(id);
        if (!staff("qf_desk") && !staff("qf_reviewer")) { requirePatient(); own(c,SecurityUtils.getUserId()); }
        return map("case",c,"alternatives",alternatives(num(c,"old_schedule")),"events",timeline("CASE",id));
    }

    public Map<String,Object> result(String requestId) {
        if (!requestId.matches("[A-Za-z0-9_-]{8,64}")) throw fail("INVALID_INPUT","请求编号不正确。");
        var saved=db.queryForList("SELECT result FROM qf_coord_request WHERE actor_id=? AND request_id=?",
            SecurityUtils.getUserId(),requestId);
        if (saved.isEmpty() || saved.get(0).get("result")==null)
            return map("status","RESULT_UNKNOWN","next_action","lookup","message","暂无已提交结果，请先核对业务状态。");
        return decode(saved.get(0).get("result"));
    }

    public List<Map<String,Object>> batchTimeline(long id) {
        if (!staff("qf_desk") && !staff("qf_reviewer")) throw fail("NO_PERMISSION","仅授权人员可查看批次时间线。");
        row("SELECT id FROM qf_batch_action WHERE id=?",id);
        return timeline("BATCH",id);
    }

    private List<Map<String,Object>> alternatives(long schedule) {
        var base=row(SLOT+" WHERE s.id=?",schedule);
        return db.queryForList(SLOT+"""
            WHERE d.dept_id=? AND s.id<>? AND s.active=1 AND s.remaining>0
            AND TIMESTAMP(s.visit_date,s.begins)>CURRENT_TIMESTAMP ORDER BY s.visit_date,s.begins LIMIT 25
            """,num(base,"dept_id"),schedule);
    }

    void notice(long id,long old,int version,String type,String trace) {
        db.update("UPDATE qf_notice_task SET status='SUPERSEDED' WHERE business_id=? AND status IN ('QUEUED','RETRY','UNKNOWN','ESCALATED','SENT')",id);
        db.update("""
            INSERT INTO qf_notice_task(event_id,business_id,owner_id,business_version,notice_type)
            SELECT ?,?,patient_id,?,? FROM qf_appointment WHERE id=?
            """,trace,id,version,type,old);
    }

    List<Map<String,Object>> timeline(String kind,long id) {
        return db.queryForList("""
            SELECT event_id,event_version,action,actor_id,result,created_at
            FROM qf_coord_event WHERE kind=? AND business_id=? ORDER BY id LIMIT 150
            """,kind,id);
    }

    Map<String,Object> record(String kind,long id,long source,long actor,int version,String action,String status,String note,String next) {
        String trace=key();
        var data=map("business_id",id,"version",version,"status",status,"trace_id",trace,"next_action",next,"note",note);
        db.update("""
            INSERT INTO qf_coord_event(event_id,kind,business_id,source_id,actor_id,event_version,action,result)
            VALUES(?,?,?,?,?,?,?,?)
            """,trace,kind,id,source,actor,version,action,encode(data));
        return data;
    }

    private Map<String,Object> caseRow(long id) { return row(CASE+" WHERE c.id=?",id); }
    private Map<String,Object> lockedCase(long id) {
        row("SELECT id FROM qf_rebook_case WHERE id=? FOR UPDATE",id);
        return caseRow(id);
    }
    private void lockSchedule(long id) { row("SELECT id FROM qf_schedule WHERE id=? FOR UPDATE",id); }
    static void version(Map<String,Object> data,int expected) { need(num(data,"version")==expected,"记录已更新，请刷新版本。"); }
    private static void own(Map<String,Object> c,long actor) {
        if (num(c,"patient_id")!=actor) throw fail("NO_PERMISSION","仅能处理本人预约。");
    }
    static boolean staff(String role) { return SecurityUtils.isAdmin()||SecurityUtils.hasRole(role); }
    static void require(String role) { if(!staff(role)) throw fail("NO_PERMISSION","当前账号没有岗位权限。"); }
    static void requirePatient() {
        if(!SecurityUtils.getLoginUser().getUser().getRoles().stream()
            .anyMatch(r->"qf_patient".equals(r.getRoleKey()) && "0".equals(r.getStatus())))
            throw fail("NO_PERMISSION","仅患者本人可以执行此操作。");
    }
    static String note(Command i) {
        if (i.note()==null || i.note().isBlank()) throw fail("INVALID_INPUT","请填写原因、处置结果或关联凭证。");
        return i.note().strip();
    }
    private static void session(Command i) {
        if (i.session_id()==null || !i.session_id().matches("[A-Za-z0-9_-]{8,64}"))
            throw fail("INVALID_INPUT","需要有效的会话编号。");
    }
    static LocalDateTime now() { return LocalDateTime.now(ZONE); }
    static LocalDateTime time(Object value) { return value instanceof Timestamp t?t.toLocalDateTime():(LocalDateTime)value; }
    static String key() { return UUID.randomUUID().toString().replace("-",""); }
    static String nullable(String value) { return value==null?"":value; }
    static String str(Map<String,Object> m,String key) { return String.valueOf(m.get(key)); }
    static long num(Map<String,Object> m,String key) { return ((Number)m.get(key)).longValue(); }
    static void need(boolean ok,String message) { if(!ok) throw fail("STATE_CONFLICT",message); }
    static ClinicService.Failure fail(String code,String text) { return new ClinicService.Failure(code,text); }
    long count(String sql,Object... values) { return db.queryForObject(sql,Long.class,values); }
    Map<String,Object> row(String sql,Object... values) {
        return db.queryForList(sql,values).stream().findFirst().orElseThrow(()->fail("NOT_FOUND","业务记录不存在。"));
    }
    String encode(Object value) {
        try { return json.writeValueAsString(value); } catch(Exception e) { throw new IllegalStateException(e); }
    }
    Map<String,Object> decode(Object value) {
        try { return json.readValue(value.toString(),new TypeReference<>(){}); } catch(Exception e) { throw new IllegalStateException(e); }
    }
    static Map<String,Object> map(Object... items) {
        Map<String,Object> data=new LinkedHashMap<>();
        for(int i=0;i<items.length;i+=2) data.put((String)items[i],items[i+1]);
        return data;
    }
}
