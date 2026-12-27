-- OCMS-TRAIN-W03 / additive V2.0 migration, simulated clinic.
CREATE TABLE IF NOT EXISTS qf_schedule_change (
  id BIGINT AUTO_INCREMENT PRIMARY KEY, schedule_id BIGINT NOT NULL UNIQUE,
  reason VARCHAR(300) NOT NULL, status VARCHAR(24) NOT NULL DEFAULT 'DRAFT',
  owner_id BIGINT NOT NULL, approved_by BIGINT NULL, version INT NOT NULL DEFAULT 1,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  FOREIGN KEY (schedule_id) REFERENCES qf_schedule(id), KEY (status,updated_at)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS qf_rebook_case (
  id BIGINT AUTO_INCREMENT PRIMARY KEY, change_id BIGINT NOT NULL, old_id BIGINT NOT NULL UNIQUE,
  new_id BIGINT NULL UNIQUE, owner_id BIGINT NOT NULL, status VARCHAR(24) NOT NULL DEFAULT 'WAIT_CONTACT',
  note VARCHAR(500) NULL, version INT NOT NULL DEFAULT 1,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  FOREIGN KEY (change_id) REFERENCES qf_schedule_change(id),
  FOREIGN KEY (old_id) REFERENCES qf_appointment(id), FOREIGN KEY (new_id) REFERENCES qf_appointment(id),
  KEY (change_id,status), KEY (owner_id,status,updated_at)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS qf_rebook_preview (
  id CHAR(32) PRIMARY KEY, case_id BIGINT NOT NULL, user_id BIGINT NOT NULL,
  session_id VARCHAR(64) NOT NULL, target_id BIGINT NOT NULL,
  case_version INT NOT NULL, rule_version VARCHAR(36) NOT NULL, snapshot JSON NOT NULL,
  status VARCHAR(12) NOT NULL DEFAULT 'PENDING', expires_at DATETIME NOT NULL, result JSON NULL,
  FOREIGN KEY (case_id) REFERENCES qf_rebook_case(id), FOREIGN KEY (target_id) REFERENCES qf_schedule(id),
  KEY (user_id,session_id,status), KEY (case_id,status)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS qf_visit_followup (
  appointment_id BIGINT PRIMARY KEY, state VARCHAR(24) NOT NULL DEFAULT 'UNRECORDED',
  owner_id BIGINT NULL, note VARCHAR(350), version INT NOT NULL DEFAULT 1,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  FOREIGN KEY (appointment_id) REFERENCES qf_appointment(id), KEY (state,updated_at)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS qf_batch_action (
  id BIGINT AUTO_INCREMENT PRIMARY KEY, batch_id BIGINT NOT NULL, cycle DATE NOT NULL,
  owner_id BIGINT NOT NULL, review_date DATE NOT NULL, reviewer_id BIGINT NULL,
  status VARCHAR(24) NOT NULL DEFAULT 'OPEN', version INT NOT NULL DEFAULT 1, note VARCHAR(350),
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  UNIQUE (batch_id,cycle), KEY (status,review_date), FOREIGN KEY (batch_id) REFERENCES qf_batch(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS qf_coord_event (
  id BIGINT AUTO_INCREMENT PRIMARY KEY, event_id CHAR(32) NOT NULL UNIQUE,
  kind VARCHAR(24) NOT NULL, business_id BIGINT NOT NULL, source_id BIGINT NOT NULL,
  actor_id BIGINT NOT NULL, event_version INT NOT NULL, action VARCHAR(30) NOT NULL,
  result JSON NOT NULL, created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY (kind,business_id,id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS qf_coord_request (
  actor_id BIGINT NOT NULL, request_id VARCHAR(64) NOT NULL, fingerprint CHAR(64) NOT NULL,
  result JSON, created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (actor_id,request_id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS qf_notice_task (
  id BIGINT AUTO_INCREMENT PRIMARY KEY, event_id CHAR(32) NOT NULL UNIQUE,
  business_id BIGINT NOT NULL, owner_id BIGINT NOT NULL, business_version INT NOT NULL,
  notice_type VARCHAR(24) NOT NULL, status VARCHAR(24) NOT NULL DEFAULT 'QUEUED',
  attempts INT NOT NULL DEFAULT 0, mode VARCHAR(16) NOT NULL DEFAULT 'SUCCESS',
  next_retry_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, last_error VARCHAR(200),
  receipt VARCHAR(64), created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  UNIQUE (business_id,business_version,notice_type), KEY (status,next_retry_at),
  FOREIGN KEY (business_id) REFERENCES qf_rebook_case(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS qf_coord_migration (
  batch_no VARCHAR(36) PRIMARY KEY, previous_appointments INT NOT NULL,
  previous_booked INT NOT NULL, previous_remaining INT NOT NULL,
  applied_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;
INSERT IGNORE INTO qf_coord_migration(batch_no,previous_appointments,previous_booked,previous_remaining)
 SELECT 'OCMS-W03-V3',COUNT(*),COALESCE(SUM(status='BOOKED'),0),
   (SELECT COALESCE(SUM(remaining),0) FROM qf_schedule) FROM qf_appointment;
INSERT IGNORE INTO qf_visit_followup(appointment_id,state)
 SELECT id,CASE WHEN status='CANCELLED' THEN 'LEGACY_CANCELLED'
   WHEN visit_date<CURRENT_DATE THEN 'HISTORICAL' ELSE 'UNRECORDED' END FROM qf_appointment;
INSERT IGNORE INTO sys_role(role_id,role_name,role_key,role_sort,data_scope,status)
 VALUES (205,'门诊审核','qf_reviewer',13,'5','0');
INSERT IGNORE INTO sys_user(user_name,nick_name,password,pwd_update_date,create_by)
 SELECT 'reviewer','实训审核员',password,NOW(),'qf_w03' FROM sys_user WHERE user_id=1
 AND NOT EXISTS (SELECT 1 FROM (SELECT user_name FROM sys_user) existing WHERE existing.user_name='reviewer');
-- Only bind the account created by this migration; existing same-name accounts remain as assigned.
INSERT IGNORE INTO sys_user_role
 SELECT user_id,205 FROM sys_user WHERE user_name='reviewer' AND create_by='qf_w03' AND del_flag='0'
 AND NOT EXISTS (SELECT 1 FROM sys_user_role WHERE user_id=sys_user.user_id);
INSERT IGNORE INTO sys_menu(menu_id,menu_name,parent_id,order_num,path,component,route_name,is_frame,menu_type,perms,icon)
 VALUES (6004,'门诊协同工作台',6000,4,'coordination','clinic/coordination/index','QfCoordination',1,'C','clinic:coordination','list');
INSERT IGNORE INTO sys_role_menu VALUES (201,6004),(202,6004),(203,6004),(205,6000),(205,6004);
