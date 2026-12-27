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
