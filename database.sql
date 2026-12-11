CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE ai_survey_db;
CREATE TABLE IF NOT EXISTS participants (
    id CHAR(24) PRIMARY KEY,
    token VARCHAR(64) NOT NULL UNIQUE,
    `condition` ENUM('A','B') NOT NULL,
    consent_at DATETIME NOT NULL,
    video_at DATETIME,
    watch_seconds DOUBLE,
    coverage DOUBLE,
    submitted_at DATETIME,
    manipulation ENUM('yes','no','unsure'),
    study_phase ENUM('demo','pilot','official') NOT NULL DEFAULT 'demo',
    config_revision VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL DEFAULT 'legacy-v15'
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS answers (
    participant_id CHAR(24) NOT NULL,
    item VARCHAR(32) NOT NULL,
    score TINYINT UNSIGNED NOT NULL,
    PRIMARY KEY (participant_id,item),
    CONSTRAINT fk_participant FOREIGN KEY (participant_id)
        REFERENCES participants(id) ON DELETE CASCADE,
    CHECK (score BETWEEN 1 AND 7)
) ENGINE=InnoDB;
SHOW TABLES;

CREATE TABLE IF NOT EXISTS randomization_state (
    id TINYINT UNSIGNED PRIMARY KEY,
    remaining VARCHAR(8) CHARACTER SET ascii COLLATE ascii_bin NOT NULL
) ENGINE=InnoDB;
INSERT INTO randomization_state (id,remaining) VALUES (1,'')
    ON DUPLICATE KEY UPDATE id=id;

CREATE TABLE IF NOT EXISTS demographics (
    participant_id char(24) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NOT NULL PRIMARY KEY,
    age_group VARCHAR(32) NOT NULL,
    gender VARCHAR(32) NOT NULL,
    education VARCHAR(32) NOT NULL,
    occupation VARCHAR(32) NOT NULL,
    ad_frequency VARCHAR(32) NOT NULL,
    ai_familiarity VARCHAR(32) NOT NULL,
    CONSTRAINT fk_demo_participant FOREIGN KEY (participant_id)
        REFERENCES participants(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- V1.5 independent allocation queues (demo, pilot, official)
INSERT INTO randomization_state (id,remaining) VALUES (1,''),(2,''),(3,'') ON DUPLICATE KEY UPDATE id=id;

CREATE TABLE IF NOT EXISTS survey_configurations (
    revision VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
    config_json LONGTEXT NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
