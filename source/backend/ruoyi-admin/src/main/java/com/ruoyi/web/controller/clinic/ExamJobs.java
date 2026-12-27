package com.ruoyi.web.controller.clinic;

import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.scheduling.annotation.EnableScheduling;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.slf4j.LoggerFactory;

@Component
@EnableScheduling
public class ExamJobs {
    private final JdbcTemplate db;
    private final ExamService service;

    public ExamJobs(JdbcTemplate db,ExamService service) {
        this.db=db;
        this.service=service;
    }

    @Scheduled(fixedDelay=2000)
    public void sweep() {
        for (long id:db.queryForList("""
            SELECT id FROM qf_resource_bundle WHERE status='HELD' AND expires_at<=NOW()
            ORDER BY expires_at LIMIT 100
            """,Long.class)) {
            try { service.expire(id); }
            catch (RuntimeException e) { LoggerFactory.getLogger(ExamJobs.class).error("检查预约释放失败 {}",id,e); }
        }
    }
}
