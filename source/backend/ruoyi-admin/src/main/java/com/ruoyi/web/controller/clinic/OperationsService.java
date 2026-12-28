package com.ruoyi.web.controller.clinic;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.time.LocalDate;
import java.util.List;
import java.util.Map;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.support.GeneratedKeyHolder;
import org.springframework.jdbc.support.KeyHolder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.TransactionDefinition;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionTemplate;
import com.ruoyi.common.utils.SecurityUtils;
import static com.ruoyi.web.controller.clinic.CoordinationService.*;

@Service
public class OperationsService {
    static final Map<String,String> EDGES=Map.of("assign","OPEN","propose","ASSIGNED","review","PROPOSED",
        "execute","APPROVED","verify","EXECUTED","close","VERIFIED","take-over","ESCALATED");
    private final CoordinationService base;
    private final JdbcTemplate db;
    private final TransactionTemplate tx;
    private final String bridge;
    private final boolean simulation;

    public OperationsService(CoordinationService base,JdbcTemplate db,PlatformTransactionManager manager,
            @Value("${qf.bridge-secret:}") String bridge,
            @Value("${qf.operations.simulation:true}") boolean simulation) {
        this.base=base; this.db=db; this.bridge=bridge; this.simulation=simulation;
        tx=new TransactionTemplate(manager);
        tx.setIsolationLevel(TransactionDefinition.ISOLATION_READ_COMMITTED);
    }

    public record Action(String action, Long business_id, Integer expected_version, String request_id,
                         Long owner_id, String note, String proposal, String business_day) {}
    public record Callback(String event_id,Long business_id,Integer event_version) {}

    public void scan(int limit) {
        for(int i=0;i<limit;i++) {
            Boolean claimed=tx.execute(s->sendNext());
            if (!Boolean.TRUE.equals(claimed)) break;
        }
    }
    private boolean sendNext() {
        var rows=db.queryForList("""
            SELECT * FROM qf_notice_task WHERE status IN ('QUEUED','RETRY','UNKNOWN')
            AND next_retry_at<=CURRENT_TIMESTAMP ORDER BY next_retry_at,id LIMIT 1 FOR UPDATE SKIP LOCKED
            """);
        if(rows.isEmpty()) return false;
        var n=rows.get(0);
        long id=num(n,"id");
        var c=latestNoticeCase(n);
        String type=str(n,"notice_type");
        boolean obsolete="STOP".equals(type) ? "REBOOKED".equals(str(c,"status")) :
            !"REBOOKED".equals(str(c,"status")) || "CANCELLED".equals(str(c,"new_status")) ||
            num(c,"version")!=num(n,"business_version");
        if(obsolete) {
            changeNotice(n,"SUPERSEDED",num(n,"attempts"),null,"旧版本已归档。",0);
            return true;
        }
        var receipts=db.queryForList("SELECT receipt FROM qf_notice_receipt WHERE event_id=?",n.get("event_id"));
        if(!receipts.isEmpty()) {
            changeNotice(n,"SENT",num(n,"attempts"),str(receipts.get(0),"receipt"),null,0);
            return true;
        }
        if ("UNKNOWN".equals(str(n,"status"))) {
            // Local adapter has a complete receipt ledger. No receipt means the send was not applied.
            changeNotice(n,"RETRY",num(n,"attempts"),null,"查回执确认未送达，进入重试。",2);
            return true;
        }
        long attempt=num(n,"attempts")+1;
        String mode=str(n,"mode");
        if("FAIL_ALWAYS".equals(mode)||("FAIL_ONCE".equals(mode)&&attempt==1)) {
            changeNotice(n,attempt>=3?"ESCALATED":"RETRY",attempt,null,"模拟发送失败。",3);
        } else if("TIMEOUT_EMPTY".equals(mode)&&attempt==1) {
            changeNotice(n,"UNKNOWN",attempt,null,"模拟请求超时，先查回执。",3);
        } else {
            String receipt=saveReceipt(n);
            if("DUPLICATE".equals(mode)) saveReceipt(n);
            if("TIMEOUT_ONCE".equals(mode)&&attempt==1)
                changeNotice(n,"UNKNOWN",attempt,null,"模拟回执超时，先查回执。",3);
            else changeNotice(n,"SENT",attempt,receipt,null,0);
        }
        return true;
    }
    private Map<String,Object> latestNoticeCase(Map<String,Object> n) {
        return base.row("SELECT c.status,c.version,a.status new_status FROM qf_rebook_case c LEFT JOIN qf_appointment a ON a.id=c.new_id WHERE c.id=?",
            n.get("business_id"));
    }
    private String saveReceipt(Map<String,Object> n) {
        String receipt="NT-"+str(n,"event_id");
        db.update("""
            INSERT IGNORE INTO qf_notice_receipt(event_id,task_id,business_id,business_version,receipt) VALUES(?,?,?,?,?)
            """,n.get("event_id"),n.get("id"),n.get("business_id"),n.get("business_version"),receipt);
        return str(base.row("SELECT receipt FROM qf_notice_receipt WHERE event_id=?",n.get("event_id")),"receipt");
    }
    private void changeNotice(Map<String,Object> item,String state,long attempts,String receipt,String error,int delay) {
        long task=num(item,"id");
        db.update("""
            UPDATE qf_notice_task SET status=?,attempts=?,receipt=COALESCE(?,receipt),last_error=?,
              next_retry_at=TIMESTAMPADD(SECOND,?,CURRENT_TIMESTAMP) WHERE id=?
            """,state,attempts,receipt,error,delay,task);
        base.record("NOTICE",task,num(item,"business_id"),0,(int)num(item,"business_version"),state,state,
            nullable(error),state.equals("ESCALATED")?"assign":"lookup");
    }

    @Transactional(isolation=Isolation.READ_COMMITTED)
    public Map<String,Object> callback(String credential,Callback input) {
        if (!simulation || bridge.length()<32 || credential==null || !MessageDigest.isEqual(bridge.getBytes(StandardCharsets.UTF_8),credential.getBytes(StandardCharsets.UTF_8)))
            throw fail("NO_PERMISSION","来源凭证无效。");
        if(input.event_id()==null||input.business_id()==null||input.event_version()==null)
            throw fail("INVALID_INPUT","缺少回执关联字段。");
        var n=base.row("SELECT * FROM qf_notice_task WHERE event_id=? FOR UPDATE",input.event_id());
        if(num(n,"business_id")!=input.business_id() || input.event_version()>num(n,"business_version"))
            throw fail("NO_PERMISSION","回执与原事件不匹配。");
        if(num(n,"business_version")!=input.event_version() || "SUPERSEDED".equals(str(n,"status"))) {
            return base.record("NOTICE",num(n,"id"),num(n,"business_id"),0,input.event_version(),"obsolete-callback","SUPERSEDED","旧版本回执已归档。","lookup");
        }
        var current=latestNoticeCase(n);
        if("STOP".equals(str(n,"notice_type")) && "REBOOKED".equals(str(current,"status")) ||
           "REBOOK".equals(str(n,"notice_type")) && "CANCELLED".equals(str(current,"new_status"))) {
            changeNotice(n,"SUPERSEDED",num(n,"attempts"),null,"旧版本回执已归档。",0);
            return map("status","SUPERSEDED");
        }
        String receipt=saveReceipt(n);
        if(!"SENT".equals(str(n,"status"))) changeNotice(n,"SENT",num(n,"attempts"),receipt,null,0);
        return map("status","SENT","receipt",receipt,"business_id",input.business_id());
    }

    @Transactional(isolation=Isolation.REPEATABLE_READ)
    public Map<String,Object> action(Action a) {
        access();
        if(a.action()==null || a.request_id()==null || !a.request_id().matches("[A-Za-z0-9_-]{8,64}") ||
           a.expected_version()==null || a.expected_version()<0 || (a.note()!=null && a.note().length()>350))
            throw fail("INVALID_INPUT","请求编号、版本或备注不正确。");
        long actor=SecurityUtils.getUserId();
        return base.once(actor,a.request_id(),a,()->"scan".equals(a.action())?reconcile(actor,day(a.business_day())):advance(actor,a));
    }

    private Map<String,Object> reconcile(long actor,LocalDate date) {
        var preview=metrics(date);
        var list=differences(date);
        int count=(int)base.count("SELECT COUNT(*) FROM qf_appointment WHERE visit_date=?",date);
        KeyHolder key=new GeneratedKeyHolder();
        db.update(conn->{
            var p=conn.prepareStatement("INSERT INTO qf_reconcile_run(owner_id,business_day,source_count,diff_count,snapshot) VALUES(?,?,?,?,?)",
                java.sql.Statement.RETURN_GENERATED_KEYS);
            p.setLong(1,actor); p.setObject(2,date); p.setInt(3,count); p.setInt(4,list.size()); p.setString(5,base.encode(preview)); return p;
        },key);
        long run=key.getKey().longValue();
        for(var item:list) {
            db.update("""
                INSERT INTO qf_reconcile_issue(run_id,issue_kind,business_id,source_version,evidence)
                VALUES(?,?,?,?,?)
                """,run,item.get("issue_kind"),item.get("business_id"),item.get("source_version"),base.encode(item));
        }
        var result=base.record("RECON",run,run,actor,1,"scan","FROZEN","已固定统计时点和差异原始快照。","assign");
        result.putAll(map("count",count,"differences",list,"metrics",preview));
        return result;
    }

    private List<Map<String,Object>> differences(LocalDate date) {
        return db.queryForList("""
            SELECT c.id business_id,c.version source_version,'MISSING_LINK' issue_kind,c.old_id,c.new_id,
              a.status observed_status,'REBOOKED needs a visible new appointment' expected_status,
              a.fee observed_fee,NULL expected_fee,NULL notice_id
            FROM qf_rebook_case c JOIN qf_appointment a ON a.id=c.old_id WHERE a.visit_date=?
              AND c.status='REBOOKED' AND c.new_id IS NULL
            UNION ALL
            SELECT c.id,c.version,'STATE_MISMATCH',c.old_id,c.new_id,a.status,'CANCELLED',a.fee,NULL,NULL
            FROM qf_rebook_case c JOIN qf_appointment a ON a.id=c.old_id WHERE a.visit_date=?
              AND c.status='REBOOKED' AND a.status<>'CANCELLED'
            UNION ALL
            SELECT c.id,c.version,'AMOUNT_MISMATCH',c.old_id,c.new_id,b.status,'recorded fee matches snapshot',
              b.fee,CAST(JSON_UNQUOTE(JSON_EXTRACT(p.snapshot,'$.after.fee')) AS DECIMAL(8,2)),NULL
            FROM qf_rebook_case c JOIN qf_appointment a ON a.id=c.old_id
              JOIN qf_appointment b ON b.id=c.new_id JOIN qf_rebook_preview p ON p.case_id=c.id AND p.status='USED'
            WHERE a.visit_date=? AND c.status='REBOOKED'
              AND b.fee<>CAST(JSON_UNQUOTE(JSON_EXTRACT(p.snapshot,'$.after.fee')) AS DECIMAL(8,2))
            UNION ALL
            SELECT c.id,c.version,'COUNT_MISMATCH',c.old_id,c.new_id,
              CONCAT('remaining=',s.remaining), CONCAT('remaining=',s.capacity-(SELECT COUNT(*) FROM qf_appointment a2 WHERE a2.schedule_id=s.id AND a2.status='BOOKED')),
              NULL,NULL,NULL
            FROM qf_rebook_case c JOIN qf_appointment a ON a.id=c.old_id
              JOIN qf_appointment b ON b.id=c.new_id JOIN qf_schedule s ON s.id=b.schedule_id
            WHERE a.visit_date=? AND c.status='REBOOKED' AND
                s.remaining<>s.capacity-(SELECT COUNT(*) FROM qf_appointment a2 WHERE a2.schedule_id=s.id AND a2.status='BOOKED')
            UNION ALL
            SELECT c.id,c.version,'NOTICE_RECOVERY',c.old_id,c.new_id,n.status,'SENT or SUPERSEDED',
              a.fee,NULL,n.id FROM qf_notice_task n JOIN qf_rebook_case c ON c.id=n.business_id
              JOIN qf_appointment a ON a.id=c.old_id
            WHERE a.visit_date=? AND n.status IN ('UNKNOWN','ESCALATED')
            """,date,date,date,date,date);
    }

    private Map<String,Object> advance(long actor,Action a) {
        if(a.business_id()==null || a.business_id()<1) throw fail("INVALID_INPUT","需要差异单编号。");
        if(List.of("review","verify","close").contains(a.action())) require("qf_reviewer");
        else require("qf_desk");
        var issue=base.row("SELECT * FROM qf_reconcile_issue WHERE id=? FOR UPDATE",a.business_id());
        version(issue,a.expected_version());
        String current=str(issue,"status");
        long bid=num(issue,"business_id");
        long issueId=a.business_id();
        String action=a.action();
        String reason=a.note()==null?"":a.note().strip();
        if(reason.isEmpty()) throw fail("INVALID_INPUT","请填写处理依据。");
        if(!"escalate".equals(action)) need(current.equals(EDGES.get(action)),"差异单当前阶段不允许此动作。");
        else need(!List.of("ESCALATED","CLOSED").contains(current),"不能升级已关闭或已升级的差异单。");
        var run=base.row("SELECT business_day FROM qf_reconcile_run WHERE id=?",issue.get("run_id"));
        LocalDate day=LocalDate.parse(run.get("business_day").toString());
        var src=base.row("SELECT version FROM qf_rebook_case WHERE id=? FOR UPDATE",bid);
        need(num(src,"version")==num(issue,"source_version"),"业务已改变，请重新发起核对。");
        Long owner=issue.get("owner_id")==null?null:num(issue,"owner_id");
        Long approver=issue.get("approver")==null?null:num(issue,"approver");
        String proposal=issue.get("proposal")==null?null:str(issue,"proposal");
        String proof=issue.get("proof")==null?null:str(issue,"proof");
        String outcome=issue.get("outcome")==null?null:str(issue,"outcome");
        String next;
        switch(action) {
            case "assign","take-over","escalate" -> {
                owner=a.owner_id()==null?actor:a.owner_id();
                need(base.count("""
                  SELECT COUNT(*) FROM sys_user u JOIN sys_user_role x ON x.user_id=u.user_id
                  JOIN sys_role r ON r.role_id=x.role_id WHERE u.user_id=? AND u.status='0' AND u.del_flag='0'
                  AND r.role_key IN ('qf_desk','qf_reviewer','admin') AND r.status='0' AND r.del_flag='0'
                  """,owner)>0,"下一责任人必须拥有有效工作台岗位。");
                next="escalate".equals(action)?"ESCALATED":"ASSIGNED";
            }
            case "propose" -> {
                need(owner!=null && owner==actor,"由分派责任人提出处理动作。");
                proposal=a.proposal();
                need("VERIFY_ONLY".equals(proposal)||("NOTICE_RETRY".equals(proposal)&&"NOTICE_RECOVERY".equals(str(issue,"issue_kind"))),
                    "只能选择与差异对应的授权动作。");
                next="PROPOSED";
            }
            case "review" -> {
                need(owner!=null && owner!=actor,"办理人不能审核自己的提案。");
                approver=actor;
                next="APPROVED";
            }
            case "execute" -> {
                need(owner!=null && owner==actor && approver!=null && approver!=actor,"仅由责任人执行独立审核通过的动作。");
                if("NOTICE_RETRY".equals(proposal)) {
                    var before=base.decode(issue.get("evidence"));
                    long task=num(before,"notice_id");
                    var n=base.row("SELECT * FROM qf_notice_task WHERE id=? AND business_id=? FOR UPDATE",task,bid);
                    need(List.of("UNKNOWN","ESCALATED","RETRY").contains(str(n,"status")),"通知状态已变，请复核最新结果。");
                    db.update("""
                      UPDATE qf_notice_task SET status=IF(status='UNKNOWN','UNKNOWN','RETRY'),next_retry_at=CURRENT_TIMESTAMP,
                        mode=IF(?,'SUCCESS',mode) WHERE id=?
                      """,simulation,task);
                }
                var ev=base.record("RECON",issueId,bid,actor,a.expected_version()+1,"execution-proof","EXECUTED",reason,"verify");
                proof=str(ev,"trace_id");
                next="EXECUTED";
            }
            case "verify","close" -> {
                need(owner!=null && owner!=actor && proof!=null,"需独立复核执行凭证。");
                String kind=str(issue,"issue_kind");
                need(differences(day).stream().noneMatch(d->num(d,"business_id")==bid && kind.equals(str(d,"issue_kind"))),
                    "差异仍存在，请等待处理结果或升级。");
                outcome=base.encode(map("matched",true,"rechecked_at",now().toString(),"reason",reason,"source",src));
                next="verify".equals(action)?"VERIFIED":"CLOSED";
            }
            default -> throw fail("INVALID_ACTION","未知异常动作。");
        }
        db.update("""
            UPDATE qf_reconcile_issue SET status=?,version=version+1,owner_id=?,proposal=?,approver=?,justification=?,proof=?,outcome=? WHERE id=?
            """,next,owner,proposal,approver,reason,proof,outcome,issueId);
        var result=base.record("RECON",issueId,bid,actor,a.expected_version()+1,action,next,reason,"lookup");
        result.put("proof",proof);
        return result;
    }

    public void runScan() { access(); scan(50); }

    static void access() {
        if(!staff("qf_desk")&&!staff("qf_reviewer")) throw fail("NO_PERMISSION","仅运营岗位可以核对异常。");
    }
    private static LocalDate day(String input) {
        try { return input==null||input.isBlank()?now().toLocalDate():LocalDate.parse(input); }
        catch(RuntimeException e) { throw fail("INVALID_INPUT","请使用 YYYY-MM-DD 日期。"); }
    }
    public Object summary(String date,String stage,Long owner,String category) {
        access();
        LocalDate d=day(date);
        return map("business_day",d,"stats",metrics(d),"issues",db.queryForList("""
            SELECT i.*,r.business_day,r.as_of FROM qf_reconcile_issue i JOIN qf_reconcile_run r ON r.id=i.run_id
            WHERE r.business_day=? AND (? IS NULL OR i.status=?) AND (? IS NULL OR i.owner_id=?)
            AND (? IS NULL OR i.issue_kind=?) ORDER BY i.id DESC LIMIT 200
            """,d,stage,stage,owner,owner,category,category),"notices",db.queryForList("""
            SELECT n.id,n.business_id,n.event_id,n.business_version,n.notice_type,n.status,n.attempts,n.receipt,n.last_error,n.next_retry_at
            FROM qf_notice_task n JOIN qf_rebook_case c ON c.id=n.business_id
             JOIN qf_appointment a ON a.id=c.old_id WHERE a.visit_date=? ORDER BY n.id DESC LIMIT 200
            """,d),"runs",db.queryForList("SELECT id,as_of,source_count,diff_count FROM qf_reconcile_run WHERE business_day=? ORDER BY id DESC LIMIT 25",d));
    }
    public Object detail(long id) {
        access();
        var i=base.row("SELECT * FROM qf_reconcile_issue WHERE id=?",id);
        return map("issue",i,"current",base.row("SELECT id,old_id,new_id,status,version FROM qf_rebook_case WHERE id=?",i.get("business_id")),
            "events",base.timeline("RECON",id));
    }
    // R05.3 待联系按未结案计算，与停诊结案条件一致。汇总与导出明细共用口径。
    private static final String UNRESOLVED = "c.status NOT IN ('REBOOKED','MANUAL_CLOSED')";
    public Object drill(String date,Long department) {
        access();
        LocalDate d=day(date);
        var ids=db.queryForList("""
           SELECT c.id,a.dept_id,c.status,c.version,c.created_at,
             (%s) waiting,(c.status='WAIT_CONTACT') first_contact_pending FROM qf_rebook_case c
             JOIN qf_appointment a ON a.id=c.old_id WHERE a.visit_date=? AND (? IS NULL OR a.dept_id=?) ORDER BY c.id
           """.formatted(UNRESOLVED),d,department,department);
        var b=db.queryForList("SELECT id,status,review_date FROM qf_batch_action WHERE review_date=? ORDER BY id",d);
        var v=db.queryForList("""
           SELECT a.id,a.dept_id,f.state FROM qf_visit_followup f JOIN qf_appointment a ON a.id=f.appointment_id
            WHERE a.visit_date=? AND (? IS NULL OR a.dept_id=?) ORDER BY a.id
           """,d,department,department);
        return map("business_day",d,"cases",ids,"batch_actions",b,"visits",v);
    }
    private Object metrics(LocalDate d) {
        var departments=db.queryForList("""
          SELECT p.id,p.name,COUNT(c.id) affected,COALESCE(SUM(c.status='REBOOKED'),0) rebooked,
           COALESCE(SUM(%s),0) waiting,
           COALESCE(SUM(c.status='WAIT_CONTACT'),0) first_contact_pending,
           COALESCE(SUM(c.status IN ('WAIT_CONFIRM','REBOOKED','MANUAL_PENDING','MANUAL_CLOSED')),0) entered
          FROM qf_department p LEFT JOIN qf_appointment a ON a.dept_id=p.id AND a.visit_date=?
          LEFT JOIN qf_rebook_case c ON c.old_id=a.id GROUP BY p.id,p.name ORDER BY p.id
          """.formatted(UNRESOLVED),d);
        var batch=base.row("""
          SELECT COUNT(*) due,COALESCE(SUM(status IN ('CLOSED','DISABLED')),0) closed FROM qf_batch_action WHERE review_date=?
          """,d);
        var visits=base.row("""
          SELECT COALESCE(SUM(f.state='CHECKED_IN'),0) checked_in,COALESCE(SUM(f.state='NO_SHOW'),0) no_show
          FROM qf_visit_followup f JOIN qf_appointment a ON a.id=f.appointment_id WHERE a.visit_date=?
          """,d);
        return map("departments",departments,"batch",batch,"visits",visits);
    }
}
