-- OCMS-TRAIN-W04 / additive operational recovery.
CREATE TABLE IF NOT EXISTS qf_notice_receipt (
 event_id CHAR(32) PRIMARY KEY, task_id BIGINT NOT NULL UNIQUE, business_id BIGINT NOT NULL,
 business_version INT NOT NULL, receipt VARCHAR(64) NOT NULL UNIQUE,
 received_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
 FOREIGN KEY (task_id) REFERENCES qf_notice_task(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS qf_reconcile_run (
 id BIGINT AUTO_INCREMENT PRIMARY KEY, owner_id BIGINT NOT NULL, business_day DATE NOT NULL,
 as_of DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, source_count INT NOT NULL DEFAULT 0,
 diff_count INT NOT NULL DEFAULT 0, snapshot JSON,
 KEY(business_day,as_of)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS qf_reconcile_issue (
 id BIGINT AUTO_INCREMENT PRIMARY KEY, run_id BIGINT NOT NULL, issue_kind VARCHAR(32) NOT NULL,
 business_id BIGINT NOT NULL, version INT NOT NULL DEFAULT 1, source_version INT NOT NULL,
 status VARCHAR(24) NOT NULL DEFAULT 'OPEN', owner_id BIGINT,
 proposal VARCHAR(28), evidence JSON NOT NULL, outcome JSON,
 approver BIGINT, justification VARCHAR(350), proof VARCHAR(64),
 updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
 UNIQUE(run_id,issue_kind,business_id), KEY(status,owner_id,updated_at),
 FOREIGN KEY(run_id) REFERENCES qf_reconcile_run(id)
) ENGINE=InnoDB;
INSERT IGNORE INTO qf_coord_migration(batch_no,previous_appointments,previous_booked,previous_remaining)
 SELECT 'OCMS-W04-V4',COUNT(*),COALESCE(SUM(status='BOOKED'),0),
   (SELECT COALESCE(SUM(remaining),0) FROM qf_schedule) FROM qf_appointment;
