-- Additive only: preserves all V3/V3.1 tables and data.
USE ai_survey_streamlit_db;
CREATE TABLE IF NOT EXISTS v40_quota (
 phase VARCHAR(8) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
 target_per_cell INT NOT NULL DEFAULT 75,
 remaining VARCHAR(160) NOT NULL DEFAULT '',
 frozen_revision CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NULL
) ENGINE=InnoDB;
INSERT INTO v40_quota(phase,target_per_cell) VALUES ('demo',75),('pilot',75),('official',75)
ON DUPLICATE KEY UPDATE phase=phase;
CREATE TABLE IF NOT EXISTS v40_configurations (
 revision CHAR(64) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
 config_json LONGTEXT NOT NULL,
 created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS v40_participants (
 id CHAR(24) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
 token_hash CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 study_phase VARCHAR(8) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 config_revision CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 stage VARCHAR(16) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 answers_json LONGTEXT NOT NULL,
 cell VARCHAR(16) CHARACTER SET ascii COLLATE ascii_bin NULL,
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
 UNIQUE KEY ux_v40_token(study_phase,token_hash),
 INDEX ix_v40_quota(study_phase,cell,quota_status,reservation_expires_at),
 INDEX ix_v40_revision(config_revision)
) ENGINE=InnoDB;
SELECT phase,target_per_cell,target_per_cell*6 AS target_total FROM v40_quota;
