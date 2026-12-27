package com.ruoyi.web.controller.clinic;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDateTime;
import java.util.*;
import static com.ruoyi.web.controller.clinic.CoordinationService.*;

@Service
public class ExamResources {
    static final Set<String> REQUIRED=Set.of("EQUIPMENT","ROOM","STAFF");
    private final JdbcTemplate db;
    private final CoordinationService coord;
    private final ReferralAccess access;

    public ExamResources(JdbcTemplate db, CoordinationService coord, ReferralAccess access) {
        this.db=db;
        this.coord=coord;
        this.access=access;
    }

    public record Entry(long campus_id,String kind,String name,long resource_id,LocalDateTime begins,
                        LocalDateTime ends,int capacity,Boolean active,Integer expected_version) {}

    public Object resources() {
        access.requireRole("qf_desk");
        return db.queryForList("""
            SELECT e.*,c.name campus FROM qf_exam_resource e JOIN qf_campus c ON c.id=e.campus_id
            ORDER BY c.id,e.kind,e.id
            """);
    }

    public List<Map<String,Object>> slots(Long campus) {
        if (campus==null) access.requireRole("qf_desk");
        return db.queryForList("""
            SELECT s.*,e.name,e.kind,e.campus_id,c.name campus,e.active enabled,
              s.capacity-s.held-s.booked remaining
            FROM qf_resource_slot s JOIN qf_exam_resource e ON e.id=s.resource_id
            JOIN qf_campus c ON c.id=e.campus_id WHERE s.ends>NOW()
              AND (? IS NULL OR (e.campus_id=? AND c.active AND e.active AND s.active AND s.begins>NOW()))
            ORDER BY s.begins,e.kind,s.id
            """,campus,campus);
    }

    @Transactional
    public Object save(boolean slot,Long id,Entry i) {
        access.requireRole("qf_desk");
        if (id!=null) {
            // Lock the resource before its slots, as in the hold transaction.
            long resource=slot ? num(coord.row("SELECT resource_id FROM qf_resource_slot WHERE id=?",id),"resource_id") : id;
            coord.row("SELECT id FROM qf_exam_resource WHERE id=? FOR UPDATE",resource);
            String table=slot ? "qf_resource_slot" : "qf_exam_resource";
            if (i.active()==null || i.expected_version()==null) throw fail("INVALID_INPUT","请提供状态和版本。");
            need(coord.count("SELECT COUNT(*) FROM qf_resource_slot WHERE "+(slot?"id":"resource_id")+
                "=? AND ends>NOW() AND held+booked>0",id)==0,"有保留或已确认的预约，无法更改。");
            need(db.update("UPDATE "+table+" SET active=?,version=version+1 WHERE id=? AND version=?",
                i.active(),id,i.expected_version())==1,"记录已更新，请刷新。");
        } else if (slot) {
            coord.row("SELECT id FROM qf_exam_resource WHERE id=? AND active FOR UPDATE",i.resource_id());
            if (i.begins()==null || i.ends()==null || !i.begins().isAfter(now()) || !i.ends().isAfter(i.begins())
                || !i.begins().toLocalDate().equals(i.ends().toLocalDate()) || i.capacity()<1 || i.capacity()>100)
                throw fail("INVALID_INPUT","请设置同一天的未来时段及 1 至 100 的容量。");
            need(coord.count("SELECT COUNT(*) FROM qf_resource_slot WHERE resource_id=? AND begins<? AND ends>?",
                i.resource_id(),i.ends(),i.begins())==0,"同一资源已有重叠时段。");
            db.update("INSERT INTO qf_resource_slot(resource_id,begins,ends,capacity) VALUES(?,?,?,?)",
                i.resource_id(),i.begins(),i.ends(),i.capacity());
        } else {
            if (i.kind()==null || !REQUIRED.contains(i.kind()) || i.name()==null || i.name().isBlank() || i.name().length()>60)
                throw fail("INVALID_INPUT","请选择资源类型并填写名称。");
            coord.row("SELECT id FROM qf_campus WHERE id=? AND active",i.campus_id());
            db.update("INSERT INTO qf_exam_resource(campus_id,kind,name) VALUES(?,?,?)",i.campus_id(),i.kind(),i.name().trim());
        }
        return map("saved",true);
    }
}
