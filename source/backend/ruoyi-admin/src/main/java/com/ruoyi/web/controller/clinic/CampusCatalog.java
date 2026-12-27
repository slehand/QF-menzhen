package com.ruoyi.web.controller.clinic;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalTime;
import java.util.List;
import java.util.Map;
import static com.ruoyi.web.controller.clinic.CoordinationService.*;

@Service
public class CampusCatalog {
    private final JdbcTemplate db;
    private final CoordinationService coord;
    private final ReferralAccess access;

    public CampusCatalog(JdbcTemplate db, CoordinationService coord, ReferralAccess access) {
        this.db=db;
        this.coord=coord;
        this.access=access;
    }

    public record Entry(long campus_id, long doctor_id, String name, String conditions,
                        LocalTime begins, LocalTime ends, Integer expected_version, Boolean active) {}

    public List<Map<String,Object>> list() {
        access.requireRole("qf_desk");
        return db.queryForList("""
            SELECT s.id,s.campus_id,c.name campus,s.name,s.service_code,s.version,s.conditions,s.active,
              s.dept_id,d.name department,s.doctor_id,p.name doctor,w.begins,w.ends
            FROM qf_campus_service s JOIN qf_campus c ON c.id=s.campus_id
            JOIN qf_department d ON d.id=s.dept_id JOIN qf_doctor p ON p.id=s.doctor_id
            JOIN qf_service_window w ON w.service_id=s.id AND w.active
            WHERE c.active AND NOT EXISTS (SELECT 1 FROM qf_campus_service n
              WHERE n.campus_id=s.campus_id AND n.service_code=s.service_code AND n.version>s.version)
            ORDER BY s.campus_id,s.dept_id,s.id
            """);
    }

    // One daily window per teaching service. Changes publish a new revision so receipts keep their original rules.
    @Transactional
    public Object publish(Long id,Entry i) {
        access.requireRole("qf_desk");
        if (i.name()==null || i.name().isBlank() || i.name().length()>80 || i.conditions()==null
            || i.conditions().isBlank() || i.conditions().length()>300 || i.begins()==null || i.ends()==null
            || !i.begins().isBefore(i.ends()) || i.active()==null)
            throw fail("INVALID_INPUT","请填写服务名称、受理条件和有效的每日开放时段。");
        coord.row("SELECT id FROM qf_campus WHERE id=? AND active FOR UPDATE",i.campus_id());
        var doctor=coord.row("SELECT dept_id FROM qf_doctor WHERE id=?",i.doctor_id());
        String code=key();
        int version=1;
        if (id!=null) {
            var old=coord.row("SELECT * FROM qf_campus_service WHERE id=? AND campus_id=? FOR UPDATE",id,i.campus_id());
            code=str(old,"service_code");
            version=(int)num(old,"version")+1;
            if (i.expected_version()==null || i.expected_version()!=version-1 || coord.count("""
                SELECT COUNT(*) FROM qf_campus_service WHERE campus_id=? AND service_code=? AND version>=?
                """,i.campus_id(),code,version)>0) throw fail("VERSION_CONFLICT","目录已更新，请刷新后重试。");
            need(coord.count("SELECT COUNT(*) FROM qf_referral_request WHERE service_id=? AND pending=1",id)==0,
                "尚有待确认或待接收的转介，请先处理后再更新。");
            db.update("UPDATE qf_campus_service SET active=0 WHERE id=?",id);
        }
        need(coord.count("""
            SELECT COUNT(*) FROM qf_campus_service WHERE campus_id=? AND doctor_id=? AND name=? AND active
            """,i.campus_id(),i.doctor_id(),i.name().trim())==0,"该院区医生已有同名服务。");
        db.update("""
            INSERT INTO qf_campus_service(campus_id,service_code,name,dept_id,doctor_id,conditions,version,valid_from,active)
            VALUES(?,?,?,?,?,?,?,CURDATE(),?)
            """,i.campus_id(),code,i.name().trim(),doctor.get("dept_id"),i.doctor_id(),i.conditions().trim(),version,i.active());
        long created=coord.count("SELECT id FROM qf_campus_service WHERE campus_id=? AND service_code=? AND version=?",
            i.campus_id(),code,version);
        db.update("INSERT INTO qf_service_window(service_id,begins,ends) VALUES(?,?,?)",created,i.begins(),i.ends());
        return map("id",created,"version",version);
    }
}
