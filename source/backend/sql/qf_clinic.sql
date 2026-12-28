CREATE TABLE IF NOT EXISTS qf_department (
  id BIGINT PRIMARY KEY, name VARCHAR(40) NOT NULL UNIQUE
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS qf_doctor (
  id BIGINT PRIMARY KEY, dept_id BIGINT NOT NULL, name VARCHAR(40) NOT NULL, account_id BIGINT UNIQUE,
  FOREIGN KEY (dept_id) REFERENCES qf_department(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS qf_schedule (
  id BIGINT AUTO_INCREMENT PRIMARY KEY, doctor_id BIGINT NOT NULL, visit_date DATE NOT NULL,
  begins TIME NOT NULL, ends TIME NOT NULL, capacity INT NOT NULL, remaining INT NOT NULL,
  fee DECIMAL(8,2) NOT NULL, active BOOLEAN NOT NULL DEFAULT TRUE,
  UNIQUE (doctor_id, visit_date, begins),
  CHECK (remaining >= 0 AND remaining <= capacity AND capacity > 0 AND fee >= 0 AND begins < ends),
  FOREIGN KEY (doctor_id) REFERENCES qf_doctor(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS qf_appointment (
  id BIGINT AUTO_INCREMENT PRIMARY KEY, number VARCHAR(24) NOT NULL UNIQUE,
  patient_id BIGINT NOT NULL, schedule_id BIGINT NOT NULL, dept_id BIGINT NOT NULL,
  visit_date DATE NOT NULL, fee DECIMAL(8,2) NOT NULL, status ENUM('BOOKED','CANCELLED') NOT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, cancelled_at DATETIME,
  booked_flag TINYINT GENERATED ALWAYS AS (IF(status='BOOKED',1,NULL)) STORED,
  UNIQUE (patient_id, dept_id, visit_date, booked_flag),
  FOREIGN KEY (schedule_id) REFERENCES qf_schedule(id),
  FOREIGN KEY (dept_id) REFERENCES qf_department(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS qf_confirmation (
  token CHAR(32) PRIMARY KEY, patient_id BIGINT NOT NULL, session_id VARCHAR(64) NOT NULL,
  action ENUM('CREATE','CANCEL') NOT NULL, target BIGINT NOT NULL, snapshot JSON NOT NULL,
  state ENUM('PENDING','VOID','USED') NOT NULL DEFAULT 'PENDING',
  expires_at DATETIME NOT NULL, result JSON,
  KEY qf_confirmation_session (patient_id,session_id,state)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS qf_medicine (
  id BIGINT PRIMARY KEY, name VARCHAR(80) NOT NULL
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS qf_batch (
  id BIGINT AUTO_INCREMENT PRIMARY KEY, medicine_id BIGINT NOT NULL, lot VARCHAR(32) NOT NULL,
  expires DATE NOT NULL, quantity INT NOT NULL, UNIQUE (medicine_id, lot), CHECK (quantity >= 0),
  FOREIGN KEY (medicine_id) REFERENCES qf_medicine(id)
) ENGINE=InnoDB;
INSERT IGNORE INTO qf_department VALUES (1,'全科'),(2,'儿科'),(3,'口腔科');
INSERT IGNORE INTO qf_doctor VALUES (1,1,'林医生',204),(2,2,'周医生',NULL),(3,3,'程医生',NULL),(4,1,'方医生',NULL);
START TRANSACTION;
INSERT IGNORE INTO qf_schedule (id,doctor_id,visit_date,begins,ends,capacity,remaining,fee) VALUES
 (101,1,CURRENT_DATE + INTERVAL 1 DAY,'09:00','10:30',12,12,15),
 (102,1,CURRENT_DATE + INTERVAL 1 DAY,'14:00','15:30',8,8,15),
 (103,2,CURRENT_DATE + INTERVAL 1 DAY,'09:30','10:30',10,10,18),
 (104,3,CURRENT_DATE + INTERVAL 1 DAY,'10:00','11:00',6,6,22),
 (105,4,CURRENT_DATE + INTERVAL 1 DAY,'09:00','10:00',3,0,15),
 (106,1,CURRENT_DATE + INTERVAL 2 DAY,'09:00','10:30',12,12,15),
 (107,2,CURRENT_DATE + INTERVAL 2 DAY,'14:00','15:30',10,10,18),
 (108,3,CURRENT_DATE + INTERVAL 2 DAY,'14:00','15:30',6,6,22),
 (109,1,CURRENT_DATE + INTERVAL 5 DAY,'16:00','17:00',10,10,15);
-- 仅在空库初始化时创建满号样例。三名模拟患者禁用登录，不占用体验患者的挂号名额。
INSERT INTO sys_user(user_name,nick_name,status,create_by)
 SELECT CONCAT('qf_demo_full_',n),CONCAT('满号样例患者',n),'1','qf_seed'
 FROM (SELECT 1 n UNION ALL SELECT 2 UNION ALL SELECT 3) demo
 WHERE NOT EXISTS (SELECT 1 FROM sys_user u WHERE u.user_name=CONCAT('qf_demo_full_',n));
INSERT INTO qf_appointment(number,patient_id,schedule_id,dept_id,visit_date,fee,status)
 SELECT CONCAT('QF-',LPAD(u.user_id,20,'0')),u.user_id,s.id,d.dept_id,s.visit_date,s.fee,'BOOKED'
 FROM qf_schedule s JOIN qf_doctor d ON d.id=s.doctor_id
 CROSS JOIN sys_user u
 WHERE s.id=105 AND s.doctor_id=4 AND s.capacity=3 AND s.remaining=0
   AND u.create_by='qf_seed' AND u.user_name IN ('qf_demo_full_1','qf_demo_full_2','qf_demo_full_3')
   AND NOT EXISTS (SELECT 1 FROM qf_appointment a WHERE a.schedule_id=s.id);
COMMIT;
INSERT IGNORE INTO qf_medicine VALUES
 (1,'模拟物资 A'),(2,'模拟物资 B'),(3,'模拟物资 C');
INSERT IGNORE INTO qf_batch VALUES
 (1,1,'QF-018',CURRENT_DATE + INTERVAL 18 DAY,36),
 (2,2,'QF-030',CURRENT_DATE + INTERVAL 30 DAY,12),
 (3,3,'QF-031',CURRENT_DATE + INTERVAL 31 DAY,24),
 (4,1,'QF-EXP',CURRENT_DATE - INTERVAL 1 DAY,4);
INSERT IGNORE INTO sys_role (role_id,role_name,role_key,role_sort,data_scope,status) VALUES
 (201,'门诊患者','qf_patient',10,'5','0'),(202,'门诊前台','qf_desk',11,'5','0'),
 (203,'门诊医生','qf_doctor',12,'5','0');
INSERT IGNORE INTO sys_user (user_id,user_name,nick_name,password,pwd_update_date)
 SELECT 201,'patient','体验患者',password,NOW() FROM sys_user WHERE user_id=1;
INSERT IGNORE INTO sys_user (user_id,user_name,nick_name,password,pwd_update_date)
 SELECT 202,'patient2','第二体验患者',password,NOW() FROM sys_user WHERE user_id=1;
INSERT IGNORE INTO sys_user (user_id,user_name,nick_name,password,pwd_update_date)
 SELECT 203,'desk','体验前台',password,NOW() FROM sys_user WHERE user_id=1;
INSERT IGNORE INTO sys_user (user_id,user_name,nick_name,password,pwd_update_date)
 SELECT 204,'doctor','体验医生',password,NOW() FROM sys_user WHERE user_id=1;
INSERT IGNORE INTO sys_user_role VALUES (201,201),(202,201),(203,202),(204,203);
INSERT IGNORE INTO sys_menu
 (menu_id,menu_name,parent_id,order_num,path,component,route_name,is_frame,menu_type,perms,icon)
 VALUES
 (6000,'门诊服务',0,1,'clinic',NULL,'QfClinic',1,'M',NULL,'guide'),
 (6001,'门诊智能助手',6000,1,'assistant','clinic/assistant/index','QfAssistant',1,'C','clinic:chat','message'),
 (6002,'门诊业务管理',6000,2,'operations','clinic/operations/index','QfOperations',1,'C','clinic:operations','list'),
 (6003,'对话审计',6000,3,'audit','clinic/audit/index','QfAudit',1,'C','clinic:audit','log');
INSERT IGNORE INTO sys_role_menu VALUES (201,6000),(201,6001),(202,6000),(202,6001),(202,6002),(203,6000),(203,6001),(203,6002);
-- 仅供隔离演示数据库使用，生产环境按原配置启用验证码。
UPDATE sys_config SET config_value='false' WHERE config_key='sys.account.captchaEnabled';
