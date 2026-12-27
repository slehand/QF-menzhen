package com.ruoyi.web.controller.clinic;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;

import java.math.BigDecimal;
import java.sql.Date;
import java.sql.Time;
import java.sql.Timestamp;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.LocalTime;
import java.time.ZoneId;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;

@Service
public class ClinicService {
    private static final ZoneId ZONE = ZoneId.of("Asia/Shanghai");
    private static final String SCHEDULE_COLUMNS = """
        SELECT s.id, d.name doctor, p.name department, s.doctor_id doctorId,
          DATE_FORMAT(s.visit_date,'%Y-%m-%d') date, TIME_FORMAT(s.begins,'%H:%i') start,
          TIME_FORMAT(s.ends,'%H:%i') end, s.capacity, s.remaining, s.fee, s.active
        FROM qf_schedule s JOIN qf_doctor d ON d.id=s.doctor_id JOIN qf_department p ON p.id=d.dept_id
        """;
    private static final String APPOINTMENT_COLUMNS = """
        SELECT a.id, a.number, a.status, a.schedule_id scheduleId, a.fee, d.name doctor,
          p.name department, DATE_FORMAT(a.visit_date,'%Y-%m-%d') date,
          TIME_FORMAT(s.begins,'%H:%i') start, TIME_FORMAT(s.ends,'%H:%i') end
        FROM qf_appointment a JOIN qf_schedule s ON s.id=a.schedule_id
          JOIN qf_doctor d ON d.id=s.doctor_id JOIN qf_department p ON p.id=a.dept_id
        """;

    private final JdbcTemplate db;
    private final ObjectMapper json;
    private final int ttl;

    public ClinicService(JdbcTemplate db, ObjectMapper json, @Value("${qf.confirmation-seconds:180}") int ttl) {
        this.db = db;
        this.json = json;
        this.ttl = ttl;
    }

    static class Failure extends RuntimeException {
        final String code;
        Failure(String code, String message) {
            super(message);
            this.code = code;
        }
    }

    public record ScheduleInput(Long doctorId, LocalDate date, LocalTime start, LocalTime end,
                                Integer capacity, BigDecimal fee) {}
    public record BatchInput(Long medicineId, String lot, LocalDate expires, Integer quantity) {}

    public List<Map<String,Object>> schedules(String dept, LocalDate date, Long doctorAccount, boolean management) {
        return db.queryForList(SCHEDULE_COLUMNS + """
            WHERE (? IS NULL OR p.name=?) AND (? IS NULL OR s.visit_date=?)
              AND (? IS NULL OR d.account_id=?) AND (? OR (s.active=1 AND s.visit_date>=?))
            ORDER BY s.visit_date,s.begins,s.id LIMIT 100
            """, dept, dept, date, date, doctorAccount, doctorAccount, management, LocalDate.now(ZONE));
    }

    public List<Map<String,Object>> mine(long user) {
        return db.queryForList(APPOINTMENT_COLUMNS + " WHERE a.patient_id=? ORDER BY a.id DESC LIMIT 50", user);
    }

    public List<Map<String,Object>> managedAppointments(Long doctorAccount) {
        return db.queryForList(APPOINTMENT_COLUMNS + " WHERE (? IS NULL OR d.account_id=?) ORDER BY a.id DESC LIMIT 100",
            doctorAccount, doctorAccount);
    }

    public List<Map<String,Object>> doctors(Long doctorAccount) {
        return db.queryForList("""
            SELECT d.id,d.name,p.name department FROM qf_doctor d JOIN qf_department p ON p.id=d.dept_id
            WHERE (? IS NULL OR d.account_id=?) ORDER BY d.id
            """, doctorAccount, doctorAccount);
    }

    public List<Map<String,Object>> medicines() {
        return db.queryForList("SELECT id,name FROM qf_medicine ORDER BY id");
    }

    public List<Map<String,Object>> batches(boolean expiring) {
        return db.queryForList("""
            SELECT b.id,b.medicine_id medicineId,m.name medicine,b.lot,
              DATE_FORMAT(b.expires,'%Y-%m-%d') expires,b.quantity,
              DATEDIFF(b.expires,?) days,
              CASE WHEN b.expires<? THEN 'EXPIRED' WHEN b.expires<=? THEN 'EXPIRING' ELSE 'NORMAL' END status
            FROM qf_batch b JOIN qf_medicine m ON m.id=b.medicine_id
            WHERE (?=0 OR (b.expires BETWEEN ? AND ? AND b.quantity>0 AND NOT EXISTS (SELECT 1 FROM qf_batch_action x WHERE x.batch_id=b.id AND x.cycle=b.expires AND x.status='DISABLED')))
            ORDER BY b.expires,b.id LIMIT 100
            """, LocalDate.now(ZONE), LocalDate.now(ZONE), LocalDate.now(ZONE).plusDays(30),
            expiring, LocalDate.now(ZONE), LocalDate.now(ZONE).plusDays(30));
    }

    @Transactional
    public void saveSchedule(Long id, ScheduleInput data) {
        if (data.doctorId() == null || data.date() == null || data.start() == null || data.end() == null
            || !data.start().isBefore(data.end()) || data.date().isBefore(LocalDate.now(ZONE))
            || data.capacity() == null || data.capacity() < 1 || data.capacity() > 500
            || data.fee() == null || data.fee().signum() < 0 || data.fee().compareTo(new BigDecimal("999999.99")) > 0
            || data.fee().stripTrailingZeros().scale() > 2) {
            throw new Failure("INVALID_SCHEDULE", "请填写有效的排班日期、时段、容量和费用。");
        }
        row("SELECT id FROM qf_doctor WHERE id=? FOR UPDATE", "DOCTOR_NOT_FOUND", "医生不存在。", data.doctorId());
        if (id != null) {
            Map<String,Object> current = row("SELECT * FROM qf_schedule WHERE id=? FOR UPDATE",
                "SCHEDULE_NOT_FOUND", "排班不存在。", id);
            if (db.queryForObject("SELECT COUNT(*) FROM qf_schedule_change WHERE schedule_id=? AND status<>'DRAFT'", Integer.class,id)>0)
                throw new Failure("STATE_CONFLICT", "该排班已被停诊变更冻结，请在协同工作台处理。");
            if (((Number)current.get("doctor_id")).longValue() != data.doctorId())
                throw new Failure("DOCTOR_FIXED", "已发布排班的医生不能更换。");
            Integer history = db.queryForObject("SELECT COUNT(*) FROM qf_appointment WHERE schedule_id=?", Integer.class, id);
            if (history != null && history > 0 &&
                (!dateValue(current.get("visit_date")).equals(data.date()) ||
                 !timeValue(current.get("begins")).equals(data.start()) ||
                 !timeValue(current.get("ends")).equals(data.end()))) {
                throw new Failure("SCHEDULE_HAS_HISTORY", "有预约历史的排班不能修改日期或时段。");
            }
        }
        Integer overlap = db.queryForObject("""
            SELECT COUNT(*) FROM qf_schedule WHERE doctor_id=? AND visit_date=?
              AND active=1 AND begins<? AND ends>? AND (? IS NULL OR id<>?)
            """, Integer.class, data.doctorId(), data.date(), data.end(), data.start(), id, id);
        if (overlap != null && overlap > 0) throw new Failure("OVERLAP", "该医生已有重叠排班。");
        if (id == null) {
            db.update("""
                INSERT INTO qf_schedule (doctor_id,visit_date,begins,ends,capacity,remaining,fee)
                VALUES (?,?,?,?,?,?,?)
                """, data.doctorId(), data.date(), data.start(), data.end(), data.capacity(), data.capacity(), data.fee());
        } else {
            int changed = db.update("""
                UPDATE qf_schedule SET visit_date=?, begins=?, ends=?,
                  remaining=?-(capacity-remaining), capacity=?, fee=?, active=1
                WHERE id=? AND capacity-remaining<=?
                """, data.date(), data.start(), data.end(), data.capacity(), data.capacity(), data.fee(), id, data.capacity());
            if (changed != 1) throw new Failure("CAPACITY_BELOW_BOOKED", "新容量小于已占用号源。");
        }
    }

    @Transactional
    public void deactivateSchedule(long id) {
        row("SELECT id FROM qf_schedule WHERE id=? FOR UPDATE", "SCHEDULE_NOT_FOUND", "排班不存在。", id);
        Integer booked = db.queryForObject("SELECT COUNT(*) FROM qf_appointment WHERE schedule_id=? AND status='BOOKED'",
            Integer.class, id);
        if (booked != null && booked > 0) throw new Failure("SCHEDULE_HAS_BOOKINGS", "排班包含有效预约。");
        db.update("UPDATE qf_schedule SET active=0 WHERE id=?", id);
    }

    @Transactional
    public void saveBatch(Long id, BatchInput data) {
        if (data.medicineId() == null || data.lot() == null || data.lot().isBlank() || data.lot().length() > 32
            || data.expires() == null || data.quantity() == null || data.quantity() < 0) {
            throw new Failure("INVALID_BATCH", "请填写药品、批次、有效期与非负库存。");
        }
        row("SELECT id FROM qf_medicine WHERE id=?", "MEDICINE_NOT_FOUND", "模拟药品不存在。", data.medicineId());
        if (id == null) {
            db.update("INSERT INTO qf_batch (medicine_id,lot,expires,quantity) VALUES (?,?,?,?)",
                data.medicineId(), data.lot().trim(), data.expires(), data.quantity());
        } else {
            row("SELECT id FROM qf_batch WHERE id=? FOR UPDATE", "BATCH_NOT_FOUND", "批次不存在。", id);
            db.update("UPDATE qf_batch SET medicine_id=?,lot=?,expires=?,quantity=? WHERE id=?",
                data.medicineId(), data.lot().trim(), data.expires(), data.quantity(), id);
        }
    }

    @Transactional
    public void deleteBatch(long id) {
        row("SELECT id FROM qf_batch WHERE id=? FOR UPDATE","BATCH_NOT_FOUND","批次不存在。",id);
        if (db.queryForObject("SELECT COUNT(*) FROM qf_batch_action WHERE batch_id=?",Integer.class,id)>0)
            throw new Failure("STATE_CONFLICT","有履约记录的批次须在协同工作台复核停用。");
        if (db.update("DELETE FROM qf_batch WHERE id=?", id) != 1)
            throw new Failure("BATCH_NOT_FOUND", "批次不存在。");
    }

    @Transactional(isolation = Isolation.READ_COMMITTED)
    public Map<String,Object> preview(long user, String session, String action, long target) {
        lockPatient(user);
        Map<String,Object> value = describe(user, action, target);
        revoke(user, session);
        String token = UUID.randomUUID().toString().replace("-", "");
        LocalDateTime expires = now().plusSeconds(ttl).withNano(0);
        db.update("""
            INSERT INTO qf_confirmation (token,patient_id,session_id,action,target,snapshot,expires_at)
            VALUES (?,?,?,?,?,?,?)
            """, token, user, session, action, target, encode(value), expires);
        value.put("confirmation", token);
        value.put("expiresAt", expires.atZone(ZONE).toOffsetDateTime().toString());
        return value;
    }

    @Transactional(isolation = Isolation.READ_COMMITTED)
    public void voidPreview(long user, String session) {
        lockPatient(user);
        revoke(user, session);
    }

    @Transactional(isolation = Isolation.READ_COMMITTED)
    public Map<String,Object> confirm(long user, String session, String token) {
        lockPatient(user);
        Map<String,Object> entry = row("""
            SELECT * FROM qf_confirmation WHERE token=? AND patient_id=? AND session_id=? FOR UPDATE
            """, "CONFIRMATION_INVALID", "确认凭证无效或不属于当前会话。", token, user, session);
        if ("USED".equals(entry.get("state"))) return decode(entry.get("result"));
        if (!"PENDING".equals(entry.get("state")) || !now().isBefore(timestamp(entry.get("expires_at")))) {
            throw new Failure("CONFIRMATION_EXPIRED", "预览已失效，请重新生成。");
        }
        String action = (String)entry.get("action");
        long target = ((Number)entry.get("target")).longValue();
        long scheduleId = action.equals("CREATE") ? target :
            ((Number)row("SELECT schedule_id FROM qf_appointment WHERE id=? AND patient_id=?",
                "APPOINTMENT_NOT_FOUND", "未找到本人预约。", target, user).get("schedule_id")).longValue();
        row("SELECT id FROM qf_schedule WHERE id=? FOR UPDATE", "SCHEDULE_NOT_FOUND", "排班不存在。", scheduleId);
        Map<String,Object> current = describe(user, action, target);
        if (!json.valueToTree(current).equals(json.valueToTree(decode(entry.get("snapshot"))))) {
            // 按 JSON 规范化数值类型后比较业务快照。
            if (!decode(encode(current)).equals(decode(entry.get("snapshot"))))
                throw new Failure("PREVIEW_CHANGED", "排班或费用有变化，请重新生成预览。");
        }
        Map<String,Object> receipt = action.equals("CREATE") ? create(user, scheduleId, current) : cancel(user, target, scheduleId);
        db.update("UPDATE qf_confirmation SET state='USED',result=? WHERE token=?", encode(receipt), token);
        return receipt;
    }

    private Map<String,Object> describe(long user, String action, long target) {
        Map<String,Object> result = new LinkedHashMap<>();
        result.put("action", action);
        if ("CREATE".equals(action)) {
            Map<String,Object> s = row(SCHEDULE_COLUMNS + " WHERE s.id=?", "SCHEDULE_NOT_FOUND", "排班不存在。", target);
            if (!Boolean.TRUE.equals(s.get("active")) || !now().isBefore(start(s)))
                throw new Failure("SCHEDULE_CLOSED", "该时段已停止预约。");
            if (((Number)s.get("remaining")).intValue() < 1)
                throw new Failure("NO_CAPACITY", "该时段已无可预约号源。");
            Integer active = db.queryForObject("""
                SELECT COUNT(*) FROM qf_appointment a JOIN qf_department p ON p.id=a.dept_id
                WHERE a.patient_id=? AND p.name=? AND a.visit_date=? AND a.status='BOOKED'
                """, Integer.class, user, s.get("department"), s.get("date"));
            if (active != null && active > 0) throw new Failure("DUPLICATE_APPOINTMENT", "同一天同一科室只能有一笔有效预约。");
            for (String key : List.of("department","doctor","date","start","end","fee")) result.put(key, s.get(key));
            result.put("scheduleId", target);
            result.put("quantity", 1);
        } else if ("CANCEL".equals(action)) {
            Map<String,Object> a = row(APPOINTMENT_COLUMNS + " WHERE a.id=? AND a.patient_id=?",
                "APPOINTMENT_NOT_FOUND", "未找到本人预约。", target, user);
            if (!"BOOKED".equals(a.get("status"))) throw new Failure("ALREADY_CANCELLED", "这笔预约已经取消。");
            if (db.queryForObject("SELECT COUNT(*) FROM qf_rebook_case WHERE old_id=? AND status IN ('WAIT_CONTACT','WAIT_CONFIRM','MANUAL_PENDING')",Integer.class,target)>0)
                throw new Failure("STATE_CONFLICT","该预约受停诊影响，请使用协同工作台改约或联系前台。");
            if (!now().isBefore(start(a).minusHours(2)))
                throw new Failure("CANCELLATION_CUTOFF", "距就诊不足或等于两小时，请联系前台处理。");
            for (String key : List.of("number","department","doctor","date","start","end","fee")) result.put(key, a.get(key));
            result.put("appointmentId", target);
            result.put("quantity", 1);
        } else throw new Failure("INVALID_ACTION", "不支持此办理操作。");
        return result;
    }

    Map<String,Object> create(long user, long schedule, Map<String,Object> current) {
        int reserved = db.update("UPDATE qf_schedule SET remaining=remaining-1 WHERE id=? AND active=1 AND remaining>0", schedule);
        if (reserved != 1) throw new Failure("NO_CAPACITY", "该时段已无可预约号源。");
        String number = "QF-" + UUID.randomUUID().toString().replace("-", "").substring(0,20).toUpperCase();
        try {
            db.update("""
                INSERT INTO qf_appointment (number,patient_id,schedule_id,dept_id,visit_date,fee,status)
                SELECT ?,?,s.id,d.dept_id,s.visit_date,?,'BOOKED'
                FROM qf_schedule s JOIN qf_doctor d ON d.id=s.doctor_id WHERE s.id=?
                """, number, user, current.get("fee"), schedule);
        } catch (DataIntegrityViolationException ex) {
            throw new Failure("APPOINTMENT_CONFLICT", "预约与已有记录冲突，请检查本人预约。");
        }
        return row(APPOINTMENT_COLUMNS + " WHERE a.number=?", "WRITE_FAILED", "预约写入失败。", number);
    }

    Map<String,Object> cancel(long user, long target, long schedule) {
        if (db.update("""
            UPDATE qf_appointment SET status='CANCELLED',cancelled_at=NOW()
              WHERE id=? AND patient_id=? AND status='BOOKED'
            """, target, user) != 1) throw new Failure("ALREADY_CANCELLED", "这笔预约已经取消。");
        if (db.update("UPDATE qf_schedule SET remaining=remaining+1 WHERE id=? AND remaining<capacity", schedule) != 1)
            throw new Failure("STOCK_CONFLICT", "号源恢复失败，请联系前台。");
        return row(APPOINTMENT_COLUMNS + " WHERE a.id=? AND a.patient_id=?",
            "WRITE_FAILED", "取消写入失败。", target, user);
    }

    void lockPatient(long user) {
        row("SELECT user_id FROM sys_user WHERE user_id=? AND status='0' AND del_flag='0' FOR UPDATE",
            "PATIENT_REQUIRED", "仅患者本人可在线办理预约。", user);
        row("""
            SELECT ur.user_id FROM sys_user_role ur JOIN sys_role r ON r.role_id=ur.role_id
            WHERE ur.user_id=? AND r.role_key='qf_patient' AND r.status='0' AND r.del_flag='0'
            """, "PATIENT_REQUIRED", "仅患者本人可在线办理预约。", user);
    }

    private void revoke(long user, String session) {
        db.update("UPDATE qf_confirmation SET state='VOID' WHERE patient_id=? AND session_id=? AND state='PENDING'", user, session);
    }

    private Map<String,Object> row(String sql, String code, String message, Object... args) {
        return db.queryForList(sql, args).stream().findFirst().orElseThrow(() -> new Failure(code, message));
    }

    private String encode(Map<String,Object> value) {
        try { return json.writeValueAsString(value); }
        catch (Exception e) { throw new IllegalStateException(e); }
    }

    private Map<String,Object> decode(Object value) {
        try { return json.readValue(value.toString(), new TypeReference<Map<String,Object>>() {}); }
        catch (Exception e) { throw new IllegalStateException(e); }
    }

    private static LocalDateTime start(Map<String,Object> row) {
        return LocalDate.parse((String)row.get("date")).atTime(LocalTime.parse((String)row.get("start")));
    }

    private static LocalDateTime now() { return LocalDateTime.now(ZONE); }
    private static LocalDateTime timestamp(Object value) {
        return value instanceof Timestamp t ? t.toLocalDateTime() : (LocalDateTime)value;
    }
    private static LocalDate dateValue(Object value) {
        return value instanceof Date d ? d.toLocalDate() : (LocalDate)value;
    }
    private static LocalTime timeValue(Object value) {
        return value instanceof Time t ? t.toLocalTime() : (LocalTime)value;
    }
}
