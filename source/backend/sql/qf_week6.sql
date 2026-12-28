-- OCMS-R09. Dated reporting capacity is separate from exam inventory.
CREATE TABLE IF NOT EXISTS qf_arrival_window (
 id BIGINT AUTO_INCREMENT PRIMARY KEY, service_id BIGINT NOT NULL,
 begins DATETIME NOT NULL, ends DATETIME NOT NULL, capacity INT NOT NULL DEFAULT 1,
 assigned INT NOT NULL DEFAULT 0, version INT NOT NULL DEFAULT 1,
 created_by BIGINT NOT NULL, created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(service_id,begins), FOREIGN KEY(service_id) REFERENCES qf_campus_service(id),
 CHECK(ends=begins+INTERVAL 30 MINUTE AND capacity>0 AND assigned BETWEEN 0 AND capacity)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS qf_arrival_record (
 id BIGINT AUTO_INCREMENT PRIMARY KEY, arrival_no VARCHAR(36) NOT NULL UNIQUE,
 referral_id BIGINT NOT NULL, window_id BIGINT NOT NULL, owner_id BIGINT NOT NULL,
 status ENUM('ASSIGNED','ARRIVED','NO_SHOW','RESCHEDULED') NOT NULL,
 version INT NOT NULL DEFAULT 1, created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
 handled_at DATETIME, handled_by BIGINT, reason VARCHAR(300), change_request VARCHAR(300),
 previous_id BIGINT UNIQUE, travel_minutes INT NOT NULL, grace_minutes INT NOT NULL,
 FOREIGN KEY(previous_id) REFERENCES qf_arrival_record(id),
 FOREIGN KEY(referral_id) REFERENCES qf_referral_request(id),
 FOREIGN KEY(window_id) REFERENCES qf_arrival_window(id), KEY(owner_id,status,created_at)
) ENGINE=InnoDB;

-- One check-in per confirmed exam. Rescheduling keeps the old source line.
CREATE TABLE IF NOT EXISTS qf_arrival_item (
 id BIGINT AUTO_INCREMENT PRIMARY KEY, arrival_id BIGINT NOT NULL UNIQUE,
 bundle_id BIGINT NOT NULL, allocated INT NOT NULL DEFAULT 1, fulfilled INT NOT NULL DEFAULT 0,
 live TINYINT DEFAULT 1, UNIQUE(bundle_id,live),
 CHECK(allocated=1 AND fulfilled BETWEEN 0 AND allocated AND (live IS NULL OR live=1)),
 FOREIGN KEY(arrival_id) REFERENCES qf_arrival_record(id),
 FOREIGN KEY(bundle_id) REFERENCES qf_resource_bundle(id)
) ENGINE=InnoDB;

-- OCMS-R10. Only teaching summaries. Source lines survive rejection and retry.
CREATE TABLE IF NOT EXISTS qf_service_handover (
 id BIGINT AUTO_INCREMENT PRIMARY KEY, handover_no VARCHAR(36) NOT NULL UNIQUE,
 patient_id BIGINT NOT NULL, campus_id BIGINT NOT NULL, applicant_id BIGINT NOT NULL,
 status ENUM('PENDING_AUTH','PENDING_RECEIVE','NEED_SUPPLEMENT','PARTIAL_ACCEPTED',
             'ACCEPTED','PARTIAL_COMPLETED','COMPLETED','REJECTED') NOT NULL,
 version INT NOT NULL DEFAULT 1, created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
 due_at DATETIME, notified_at DATETIME, closed_at DATETIME, reason VARCHAR(300),
 FOREIGN KEY(campus_id) REFERENCES qf_campus(id), KEY(patient_id,status),KEY(campus_id,status,created_at)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS qf_material_item (
 id BIGINT AUTO_INCREMENT PRIMARY KEY, handover_id BIGINT NOT NULL,
 kind ENUM('IDENTITY','APPLICATION','REFERRAL') NOT NULL,
 status ENUM('MISSING','SUPPLIED','ACCEPTED','COMPLETED') NOT NULL DEFAULT 'MISSING',
 summary VARCHAR(120), supplied_at DATETIME, accepted_by BIGINT, accepted_at DATETIME,
 confirmed_by BIGINT, confirmed_at DATETIME,
 UNIQUE(id,kind), FOREIGN KEY(handover_id) REFERENCES qf_service_handover(id),
 KEY(handover_id,status)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS qf_handover_source (
 material_id BIGINT PRIMARY KEY, arrival_item_id BIGINT NOT NULL,
 kind ENUM('IDENTITY','APPLICATION','REFERRAL') NOT NULL,
 allocated INT NOT NULL DEFAULT 1, settled INT NOT NULL DEFAULT 0, live TINYINT DEFAULT 1,
 CHECK(allocated=1 AND settled BETWEEN 0 AND allocated AND (live=1 OR live IS NULL)),
 UNIQUE(arrival_item_id,kind,live),
 FOREIGN KEY(material_id,kind) REFERENCES qf_material_item(id,kind),
 FOREIGN KEY(arrival_item_id) REFERENCES qf_arrival_item(id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS qf_material_authorization (
 id BIGINT AUTO_INCREMENT PRIMARY KEY, handover_id BIGINT NOT NULL, patient_id BIGINT NOT NULL,
 receiver_id BIGINT NOT NULL, scope ENUM('ADMIN_SUMMARY') NOT NULL DEFAULT 'ADMIN_SUMMARY',
 granted_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, valid_to DATETIME NOT NULL, revoked_at DATETIME,
 active TINYINT GENERATED ALWAYS AS (IF(revoked_at IS NULL,1,NULL)) STORED,
 UNIQUE(handover_id,active), FOREIGN KEY(handover_id) REFERENCES qf_service_handover(id),
 KEY(receiver_id,valid_to)
) ENGINE=InnoDB;

-- OCMS-R11. One immutable set of administrative rows per reconciliation run.
CREATE TABLE IF NOT EXISTS qf_fulfillment_snapshot (
 id CHAR(32) PRIMARY KEY, actor_id BIGINT NOT NULL, scope_key VARCHAR(512) NOT NULL,
 as_of DATETIME(6) NOT NULL, payload JSON NOT NULL,
 KEY(actor_id,as_of)
) ENGINE=InnoDB;
