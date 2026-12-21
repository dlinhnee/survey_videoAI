-- V3.1: additive tables only. V3.0 data and quota are unchanged.
USE ai_survey_streamlit_db;
CREATE TABLE IF NOT EXISTS v31_quota (
 phase VARCHAR(8) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
 target_a INT NOT NULL, target_b INT NOT NULL,
 remaining VARCHAR(8) CHARACTER SET ascii COLLATE ascii_bin NOT NULL DEFAULT '',
 frozen_revision CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NULL
) ENGINE=InnoDB;
INSERT INTO v31_quota (phase,target_a,target_b) VALUES ('demo',150,150),('pilot',150,150),('official',150,150) ON DUPLICATE KEY UPDATE phase=phase;
CREATE TABLE IF NOT EXISTS v31_configurations (
 revision CHAR(64) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
 config_json LONGTEXT NOT NULL,
 created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS v31_participants (
 id CHAR(24) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
 token_hash CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL UNIQUE,
 study_phase VARCHAR(8) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 config_revision CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 stage VARCHAR(16) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 answers_json LONGTEXT NOT NULL,
 `condition` CHAR(1) CHARACTER SET ascii COLLATE ascii_bin NULL,
 consent_at DATETIME NOT NULL,
 assigned_at DATETIME NULL,
 video_at DATETIME NULL,
 submitted_at DATETIME NULL,
 last_activity_at DATETIME NOT NULL,
 reservation_expires_at DATETIME NULL,
 allocation_method VARCHAR(20) NULL,
 quota_status VARCHAR(12) NULL,
 screenout_reason VARCHAR(32) NULL,
 watch_seconds DOUBLE NULL,
 coverage DOUBLE NULL,
 INDEX ix_v31_quota (study_phase,`condition`,quota_status,reservation_expires_at),
 INDEX ix_v31_revision (config_revision)
) ENGINE=InnoDB;
SELECT phase,target_a,target_b FROM v31_quota;
