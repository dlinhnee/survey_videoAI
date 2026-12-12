-- Run ONLY on Survey_Cloud in MySQL Workbench. New isolated schema; no DROP.
CREATE DATABASE IF NOT EXISTS ai_survey_streamlit_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE ai_survey_streamlit_db;
CREATE TABLE IF NOT EXISTS study_quota (
 phase VARCHAR(8) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
 target_a INT NOT NULL, target_b INT NOT NULL,
 remaining VARCHAR(8) CHARACTER SET ascii COLLATE ascii_bin NOT NULL DEFAULT '',
 frozen_revision CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NULL
) ENGINE=InnoDB;
INSERT INTO study_quota (phase,target_a,target_b) VALUES ('demo',150,150),('pilot',150,150),('official',150,150) ON DUPLICATE KEY UPDATE phase=phase;
CREATE TABLE IF NOT EXISTS survey_configurations (
 revision CHAR(64) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
 config_json LONGTEXT NOT NULL, created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS participants (
 id CHAR(24) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
 token_hash CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL UNIQUE,
 study_phase VARCHAR(8) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 config_revision CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 `condition` CHAR(1) CHARACTER SET ascii COLLATE ascii_bin NULL,
 consent_at DATETIME NOT NULL, assigned_at DATETIME NULL, last_activity_at DATETIME NOT NULL,
 reservation_expires_at DATETIME NULL,
 allocation_method VARCHAR(20) NULL,
 video_at DATETIME NULL, watch_seconds DOUBLE NULL, coverage DOUBLE NULL,
 submitted_at DATETIME NULL, manipulation VARCHAR(8) NULL,
 quota_status VARCHAR(12) NULL,
 INDEX ix_quota (study_phase, `condition`, quota_status, reservation_expires_at)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS demographics (
 participant_id CHAR(24) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
 respondent_name VARCHAR(100) NULL, birth_year SMALLINT NULL, age_group VARCHAR(32) NOT NULL,
 gender VARCHAR(32) NOT NULL, education VARCHAR(32) NOT NULL, occupation VARCHAR(32) NOT NULL,
 ad_frequency VARCHAR(32) NOT NULL, ai_familiarity VARCHAR(32) NULL,
 CONSTRAINT fk_v3_demographics FOREIGN KEY (participant_id) REFERENCES participants(id) ON DELETE CASCADE
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS answers (
 participant_id CHAR(24) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 item VARCHAR(32) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 score TINYINT UNSIGNED NOT NULL,
 PRIMARY KEY (participant_id,item),
 CONSTRAINT fk_v3_answers FOREIGN KEY (participant_id) REFERENCES participants(id) ON DELETE CASCADE
) ENGINE=InnoDB;
SHOW TABLES;
SELECT phase,target_a,target_b FROM study_quota;
