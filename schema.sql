-- =====================================================================
-- SecureDoc AI - MySQL schema (MySQL 8.0+ / MariaDB 10.5+)
-- Run:  mysql -u root -p < schema.sql
-- Then create the application user (see README) and put its password in .env
--
-- Privacy rule: no extracted ORIGINAL sensitive text is stored anywhere in
-- this database. Only counts, offsets and already-masked values are kept.
-- =====================================================================

CREATE DATABASE IF NOT EXISTS securedoc_ai
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE securedoc_ai;

-- One row per uploaded document (also serves as the history table)
CREATE TABLE IF NOT EXISTS documents (
    id                INT UNSIGNED NOT NULL AUTO_INCREMENT,
    original_filename VARCHAR(255) NOT NULL,              -- sanitised by secure_filename()
    stored_filename   VARCHAR(64)  NOT NULL,              -- random UUID name on disk
    file_type         ENUM('pdf','txt') NOT NULL,
    file_size_bytes   INT UNSIGNED NOT NULL,
    page_count        INT UNSIGNED NOT NULL DEFAULT 0,
    status            ENUM('uploaded','detected','masked','no_text','failed') NOT NULL DEFAULT 'uploaded',
    total_pii         INT UNSIGNED NOT NULL DEFAULT 0,
    mobile_count      INT UNSIGNED NOT NULL DEFAULT 0,
    email_count       INT UNSIGNED NOT NULL DEFAULT 0,
    aadhaar_count     INT UNSIGNED NOT NULL DEFAULT 0,
    pan_count         INT UNSIGNED NOT NULL DEFAULT 0,
    pin_count         INT UNSIGNED NOT NULL DEFAULT 0,
    dob_count         INT UNSIGNED NOT NULL DEFAULT 0,
    masked_filename   VARCHAR(80)  NULL,
    error_message     VARCHAR(255) NULL,
    uploaded_at       TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    processed_at      TIMESTAMP    NULL DEFAULT NULL,
    updated_at        TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_documents_stored (stored_filename),
    KEY idx_documents_status (status),
    KEY idx_documents_uploaded (uploaded_at)
) ENGINE=InnoDB;

-- One row per detected item. Holds position + MASKED value only.
CREATE TABLE IF NOT EXISTS detection_results (
    id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    document_id   INT UNSIGNED NOT NULL,
    category      ENUM('MOBILE','EMAIL','AADHAAR','PAN','PIN','DOB') NOT NULL,
    start_offset  INT UNSIGNED NOT NULL,
    end_offset    INT UNSIGNED NOT NULL,
    masked_value  VARCHAR(255) NOT NULL,
    confidence    ENUM('high','medium','low') NOT NULL,
    created_at    TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    KEY idx_detection_document (document_id),
    KEY idx_detection_category (category),
    CONSTRAINT fk_detection_document
        FOREIGN KEY (document_id) REFERENCES documents (id)
        ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB;

-- Example: create a least-privilege application user (change the password!)
-- CREATE USER IF NOT EXISTS 'securedoc_user'@'localhost' IDENTIFIED BY 'choose-a-strong-password';
-- GRANT SELECT, INSERT, UPDATE, DELETE ON securedoc_ai.* TO 'securedoc_user'@'localhost';
-- FLUSH PRIVILEGES;
