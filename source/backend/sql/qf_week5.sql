-- Day 21 / OCMS-R06. All legacy schedules belong to MAIN in the teaching dataset.
CREATE TABLE IF NOT EXISTS qf_campus (
 id BIGINT AUTO_INCREMENT PRIMARY KEY, code VARCHAR(16) NOT NULL UNIQUE,
 name VARCHAR(60) NOT NULL, active BOOLEAN NOT NULL DEFAULT TRUE
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS qf_campus_staff (
 user_id BIGINT NOT NULL, campus_id BIGINT NOT NULL, duty VARCHAR(16) NOT NULL,
 active BOOLEAN NOT NULL DEFAULT TRUE, PRIMARY KEY(user_id,campus_id,duty),
 FOREIGN KEY(campus_id) REFERENCES qf_campus(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS qf_campus_service (
 id BIGINT AUTO_INCREMENT PRIMARY KEY, campus_id BIGINT NOT NULL, service_code VARCHAR(32) NOT NULL,
 name VARCHAR(80) NOT NULL, dept_id BIGINT NOT NULL, doctor_id BIGINT NOT NULL,
 conditions VARCHAR(300) NOT NULL, version INT NOT NULL DEFAULT 1,
 valid_from DATE NOT NULL, valid_to DATE, active BOOLEAN NOT NULL DEFAULT TRUE,
 UNIQUE(campus_id,service_code,version), KEY(dept_id,active,valid_from),
 FOREIGN KEY(campus_id) REFERENCES qf_campus(id), FOREIGN KEY(dept_id) REFERENCES qf_department(id),
 FOREIGN KEY(doctor_id) REFERENCES qf_doctor(id), CHECK(valid_to IS NULL OR valid_to>valid_from)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS qf_service_window (
 id BIGINT AUTO_INCREMENT PRIMARY KEY, service_id BIGINT NOT NULL, begins TIME NOT NULL, ends TIME NOT NULL,
 active BOOLEAN NOT NULL DEFAULT TRUE, UNIQUE(service_id,begins), CHECK(begins<ends),
 FOREIGN KEY(service_id) REFERENCES qf_campus_service(id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS qf_week5_source (
 appointment_id BIGINT PRIMARY KEY, campus_id BIGINT NOT NULL, batch_no VARCHAR(40) NOT NULL,
 FOREIGN KEY(appointment_id) REFERENCES qf_appointment(id), FOREIGN KEY(campus_id) REFERENCES qf_campus(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS qf_week5_import (
 batch_no VARCHAR(40) NOT NULL, line_no BIGINT NOT NULL, appointment_id BIGINT NOT NULL,
 patient_id BIGINT NOT NULL, campus_code VARCHAR(16) NOT NULL,
 PRIMARY KEY(batch_no,line_no), KEY(appointment_id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS qf_week5_error (
 batch_no VARCHAR(40) NOT NULL, line_no BIGINT NOT NULL, appointment_id BIGINT NOT NULL,
 error_code VARCHAR(24) NOT NULL, detail VARCHAR(150) NOT NULL, created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
 PRIMARY KEY(batch_no,line_no,error_code)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS qf_week5_migration (
 batch_no VARCHAR(40) PRIMARY KEY, source_count INT NOT NULL, success_count INT NOT NULL,
 failed_count INT NOT NULL, applied_at DATETIME DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS qf_referral_request (
 id BIGINT AUTO_INCREMENT PRIMARY KEY, referral_no VARCHAR(36) NOT NULL UNIQUE,
 appointment_id BIGINT NOT NULL, patient_id BIGINT NOT NULL, source_campus_id BIGINT NOT NULL,
 target_campus_id BIGINT NOT NULL, service_id BIGINT NOT NULL, service_version INT NOT NULL,
 source_snapshot CHAR(64) NOT NULL, owner_id BIGINT NOT NULL, confirmed_at DATETIME,
 status ENUM('WAIT_PATIENT','SUBMITTED','ACCEPTED','REJECTED','WITHDRAWN') NOT NULL,
 version INT NOT NULL DEFAULT 1, created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
 pending TINYINT GENERATED ALWAYS AS (IF(status IN ('WAIT_PATIENT','SUBMITTED'),1,NULL)) STORED,
 UNIQUE(appointment_id,service_id,pending), KEY(target_campus_id,status,created_at),
 KEY(patient_id,status), KEY(owner_id,status), CHECK(source_campus_id<>target_campus_id),
 FOREIGN KEY(appointment_id) REFERENCES qf_appointment(id), FOREIGN KEY(service_id) REFERENCES qf_campus_service(id),
 FOREIGN KEY(source_campus_id) REFERENCES qf_campus(id), FOREIGN KEY(target_campus_id) REFERENCES qf_campus(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS qf_referral_acceptance (
 referral_id BIGINT PRIMARY KEY, receiver_id BIGINT NOT NULL, decision ENUM('ACCEPTED','REJECTED') NOT NULL,
 reason VARCHAR(300), created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
 FOREIGN KEY(referral_id) REFERENCES qf_referral_request(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS qf_service_authorization (
 referral_id BIGINT NOT NULL, patient_id BIGINT NOT NULL, campus_id BIGINT NOT NULL,
 scope VARCHAR(24) NOT NULL, active BOOLEAN NOT NULL DEFAULT TRUE, valid_to DATETIME,
 PRIMARY KEY(referral_id,scope), FOREIGN KEY(referral_id) REFERENCES qf_referral_request(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS qf_service_preview (
 id CHAR(32) PRIMARY KEY, user_id BIGINT NOT NULL, action VARCHAR(20) NOT NULL,
 appointment_id BIGINT NOT NULL, service_id BIGINT NOT NULL, referral_id BIGINT,
 snapshot CHAR(64) NOT NULL, version INT NOT NULL, expires_at DATETIME NOT NULL,
 used BOOLEAN NOT NULL DEFAULT FALSE, KEY(user_id,expires_at)
) ENGINE=InnoDB;

START TRANSACTION;
INSERT IGNORE INTO qf_campus(code,name) VALUES ('MAIN','青枫本院区'),('EAST','青枫东院区');
INSERT IGNORE INTO qf_campus_service(campus_id,service_code,name,dept_id,doctor_id,conditions,valid_from)
 SELECT c.id,CONCAT('ADMIN-',d.id),'检查预约行政受理',d.dept_id,d.id,
 '同科有效挂号，患者本人确认转介。检查预约另需人工申请。','2020-01-01'
 FROM qf_campus c CROSS JOIN qf_doctor d WHERE c.code IN ('MAIN','EAST') AND d.id IN (1,2,3);
INSERT IGNORE INTO qf_service_window(service_id,begins,ends)
 SELECT id,'08:00','17:00' FROM qf_campus_service WHERE service_code IN ('ADMIN-1','ADMIN-2','ADMIN-3') AND version=1;

-- Only bind newly created demo accounts. Never reset an existing password or restore a revoked role.
INSERT INTO sys_role(role_name,role_key,role_sort,data_scope,status)
 SELECT '院区接收岗','qf_receiver',14,'5','0' FROM DUAL
 WHERE NOT EXISTS (SELECT 1 FROM sys_role WHERE role_key='qf_receiver');
CREATE TEMPORARY TABLE w5_accounts AS
 SELECT c.id campus_id,CONCAT('receiver_',LOWER(c.code)) login_name,CONCAT(c.name,'接收员') nick
 FROM qf_campus c WHERE c.code IN ('MAIN','EAST')
 AND NOT EXISTS (SELECT 1 FROM sys_user u WHERE u.user_name=CONCAT('receiver_',LOWER(c.code)));
INSERT INTO sys_user(user_name,nick_name,password,pwd_update_date,create_by)
 SELECT login_name,nick,'$2a$10$7JB720yubVSZvUI0rEqK/.VqGOZTH.ulu33dHOiBE8ByOhJIrdAu2',NOW(),'qf_w05'
 FROM w5_accounts;
INSERT INTO sys_user_role
 SELECT u.user_id,r.role_id FROM w5_accounts a JOIN sys_user u ON u.user_name=a.login_name
 JOIN sys_role r ON r.role_key='qf_receiver';
INSERT INTO qf_campus_staff(user_id,campus_id,duty)
 SELECT u.user_id,a.campus_id,'RECEIVE' FROM w5_accounts a JOIN sys_user u ON u.user_name=a.login_name;
DROP TEMPORARY TABLE w5_accounts;
INSERT IGNORE INTO qf_campus_staff(user_id,campus_id,duty)
 SELECT u.user_id,c.id,'DESK' FROM sys_user u JOIN qf_campus c ON c.code='MAIN'
 WHERE u.user_id=203 AND u.user_name='desk';
COMMIT;

-- Day 22. Cross-campus directory maintenance is a separate front-desk permission.
INSERT IGNORE INTO sys_menu(menu_id,menu_name,parent_id,order_num,path,component,route_name,is_frame,is_cache,menu_type,perms,icon)
 VALUES (6005,'跨院区服务协同',6000,5,'referrals','clinic/referrals/index','QfReferrals',1,1,'C','clinic:referrals','tree'),
        (6006,'维护院区目录',6005,1,'',NULL,'',1,1,'F','clinic:catalog','');
INSERT IGNORE INTO sys_role_menu(role_id,menu_id)
 SELECT role_id,6005 FROM sys_role WHERE role_key IN ('qf_patient','qf_receiver','qf_desk')
 UNION ALL SELECT role_id,6000 FROM sys_role WHERE role_key='qf_receiver'
 UNION ALL SELECT role_id,6006 FROM sys_role WHERE role_key='qf_desk';

-- Day 23 / OCMS-R07. One unit of each type per teaching appointment.
CREATE TABLE IF NOT EXISTS qf_exam_request (
 id BIGINT AUTO_INCREMENT PRIMARY KEY, request_no VARCHAR(40) NOT NULL UNIQUE,
 referral_id BIGINT NOT NULL, item_name VARCHAR(80) NOT NULL, created_by BIGINT NOT NULL,
 shared BOOLEAN NOT NULL DEFAULT FALSE, version INT NOT NULL DEFAULT 1,
 created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
 FOREIGN KEY(referral_id) REFERENCES qf_referral_request(id), KEY(referral_id,created_at)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS qf_exam_resource (
 id BIGINT AUTO_INCREMENT PRIMARY KEY, campus_id BIGINT NOT NULL,
 kind ENUM('EQUIPMENT','ROOM','STAFF') NOT NULL, name VARCHAR(60) NOT NULL,
 active BOOLEAN NOT NULL DEFAULT TRUE, version INT NOT NULL DEFAULT 1,
 UNIQUE(campus_id,kind,name), FOREIGN KEY(campus_id) REFERENCES qf_campus(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS qf_resource_slot (
 id BIGINT AUTO_INCREMENT PRIMARY KEY, resource_id BIGINT NOT NULL, begins DATETIME NOT NULL, ends DATETIME NOT NULL,
 capacity INT NOT NULL, held INT NOT NULL DEFAULT 0, booked INT NOT NULL DEFAULT 0,
 active BOOLEAN NOT NULL DEFAULT TRUE, version INT NOT NULL DEFAULT 1,
 CHECK (ends>begins AND capacity>0 AND held>=0 AND booked>=0 AND held+booked<=capacity),
 UNIQUE(resource_id,begins), KEY(begins,ends,active),
 FOREIGN KEY(resource_id) REFERENCES qf_exam_resource(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS qf_exam_preview (
 id CHAR(32) PRIMARY KEY, exam_id BIGINT NOT NULL, actor_id BIGINT NOT NULL, exam_version INT NOT NULL,
 slot_snapshot JSON NOT NULL, expires_at DATETIME NOT NULL,
 FOREIGN KEY(exam_id) REFERENCES qf_exam_request(id), KEY(actor_id,expires_at)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS qf_resource_bundle (
 id BIGINT AUTO_INCREMENT PRIMARY KEY, booking_no VARCHAR(36) NOT NULL UNIQUE,
 exam_id BIGINT NOT NULL, preview_id CHAR(32) NOT NULL UNIQUE, holder_id BIGINT NOT NULL,
 begins DATETIME NOT NULL, ends DATETIME NOT NULL, expires_at DATETIME NOT NULL,
 status ENUM('HELD','CONFIRMED','RELEASED','EXPIRED') NOT NULL, version INT NOT NULL DEFAULT 1,
 confirmed_at DATETIME, created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
 live TINYINT GENERATED ALWAYS AS (IF(status IN ('HELD','CONFIRMED'),1,NULL)) STORED,
 UNIQUE(exam_id,live), KEY(status,expires_at), FOREIGN KEY(exam_id) REFERENCES qf_exam_request(id),
 FOREIGN KEY(preview_id) REFERENCES qf_exam_preview(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS qf_resource_bundle_item (
 bundle_id BIGINT NOT NULL, slot_id BIGINT NOT NULL, kind ENUM('EQUIPMENT','ROOM','STAFF') NOT NULL,
 PRIMARY KEY(bundle_id,kind), UNIQUE(bundle_id,slot_id),
 FOREIGN KEY(bundle_id) REFERENCES qf_resource_bundle(id), FOREIGN KEY(slot_id) REFERENCES qf_resource_slot(id)
) ENGINE=InnoDB;

INSERT IGNORE INTO qf_exam_resource(campus_id,kind,name)
 SELECT c.id,t.kind,t.label FROM qf_campus c CROSS JOIN (
 SELECT 'EQUIPMENT' kind,'模拟设备 01' label UNION ALL SELECT 'ROOM','检查室 01'
 UNION ALL SELECT 'STAFF','服务人员 01') t WHERE c.code IN ('MAIN','EAST');
-- Daily demonstration slots. Re-running for the same day never resets stock.
INSERT IGNORE INTO qf_resource_slot(resource_id,begins,ends,capacity)
 SELECT e.id,TIMESTAMP(CURDATE()+INTERVAL 1 DAY,t.starts),TIMESTAMP(CURDATE()+INTERVAL 1 DAY,t.finishes),1
 FROM qf_exam_resource e CROSS JOIN (SELECT '11:00:00' starts,'11:30:00' finishes
 UNION ALL SELECT '14:00:00','14:30:00' UNION ALL SELECT '15:00:00','15:30:00') t
 WHERE e.name IN ('模拟设备 01','检查室 01','服务人员 01')
 AND NOT EXISTS (SELECT 1 FROM qf_resource_slot s WHERE s.resource_id=e.id
 AND s.begins<TIMESTAMP(CURDATE()+INTERVAL 1 DAY,t.finishes) AND s.ends>TIMESTAMP(CURDATE()+INTERVAL 1 DAY,t.starts));

-- Day 24. A paper application can precede transfer acceptance. It is not a booking.
CREATE TABLE IF NOT EXISTS qf_exam_intake (
 request_no VARCHAR(40) PRIMARY KEY, appointment_id BIGINT NOT NULL, service_id BIGINT NOT NULL,
 item_name VARCHAR(80) NOT NULL, created_by BIGINT NOT NULL, created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
 FOREIGN KEY(appointment_id) REFERENCES qf_appointment(id), FOREIGN KEY(service_id) REFERENCES qf_campus_service(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS qf_referral_draft (
 id BIGINT AUTO_INCREMENT PRIMARY KEY, draft_no VARCHAR(36) NOT NULL UNIQUE,
 trace_id CHAR(20) NOT NULL UNIQUE, creator_id BIGINT NOT NULL, appointment_id BIGINT NOT NULL,
 request_no VARCHAR(40) NOT NULL, service_id BIGINT NOT NULL, service_version INT NOT NULL,
 snapshot JSON NOT NULL, evidence JSON NOT NULL, created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
 FOREIGN KEY(appointment_id) REFERENCES qf_appointment(id), FOREIGN KEY(service_id) REFERENCES qf_campus_service(id),
 KEY(creator_id,created_at), KEY(appointment_id,request_no)
) ENGINE=InnoDB;
-- Receiver access to the assistant still requires per-referral and per-exam grants.
INSERT IGNORE INTO sys_role_menu(role_id,menu_id) SELECT role_id,6001 FROM sys_role WHERE role_key='qf_receiver';
