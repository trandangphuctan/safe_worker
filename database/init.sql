-- Safe Worker Database Initialization Script (v2.0)
-- Charset: utf8mb4, Collation: utf8mb4_unicode_ci

CREATE DATABASE IF NOT EXISTS `safe_worker`
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_unicode_ci;

USE `safe_worker`;

-- 1. Table: admins (Người dùng hệ thống: ADMIN & HR)
CREATE TABLE IF NOT EXISTS `admins` (
    `id` INT AUTO_INCREMENT PRIMARY KEY,
    `username` VARCHAR(50) NOT NULL UNIQUE,
    `password_hash` VARCHAR(255) NOT NULL,
    `full_name` VARCHAR(100) NOT NULL,
    `role` VARCHAR(20) NOT NULL DEFAULT 'ADMIN' COMMENT 'ADMIN hoặc HR',
    `status` VARCHAR(20) NOT NULL DEFAULT 'ACTIVE' COMMENT 'ACTIVE hoặc LOCKED',
    `department_scope` VARCHAR(255) NULL DEFAULT 'ALL' COMMENT 'Phạm vi phòng ban quản lý cho HR (ALL hoặc mã phòng ban)',
    `email` VARCHAR(100) NULL,
    `phone` VARCHAR(20) NULL,
    `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 2. Table: departments (Phòng ban & Bộ phận)
CREATE TABLE IF NOT EXISTS `departments` (
    `id` INT AUTO_INCREMENT PRIMARY KEY,
    `code` VARCHAR(50) NOT NULL UNIQUE,
    `name` VARCHAR(100) NOT NULL,
    `manager_name` VARCHAR(100) NULL,
    `description` TEXT NULL,
    `status` VARCHAR(20) NOT NULL DEFAULT 'ACTIVE',
    `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 3. Table: work_areas (Khu vực làm việc)
CREATE TABLE IF NOT EXISTS `work_areas` (
    `id` INT AUTO_INCREMENT PRIMARY KEY,
    `code` VARCHAR(50) NOT NULL UNIQUE,
    `name` VARCHAR(100) NOT NULL,
    `risk_level` VARCHAR(20) NOT NULL DEFAULT 'MEDIUM',
    `description` TEXT NULL,
    `status` VARCHAR(20) NOT NULL DEFAULT 'ACTIVE',
    `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 4. Table: workers (Hồ sơ công nhân)
CREATE TABLE IF NOT EXISTS `workers` (
    `id` INT AUTO_INCREMENT PRIMARY KEY,
    `worker_code` VARCHAR(50) NOT NULL UNIQUE,
    `full_name` VARCHAR(100) NOT NULL,
    `date_of_birth` DATE NULL,
    `gender` VARCHAR(10) NULL,
    `phone` VARCHAR(20) NULL,
    `department` VARCHAR(100) NULL,
    `work_area` VARCHAR(100) NULL,
    `position` VARCHAR(100) NULL,
    `hire_date` DATE NULL,
    `face_image` VARCHAR(255) NULL,
    `face_embedding` LONGTEXT NULL COMMENT 'ArcFace embedding vector (JSON string).',
    `face_registration_status` VARCHAR(30) NOT NULL DEFAULT 'NOT_REGISTERED' COMMENT 'NOT_REGISTERED, REGISTERING, REGISTERED, REGISTRATION_FAILED',
    `face_registered_at` DATETIME NULL,
    `face_registration_notes` TEXT NULL,
    `status` VARCHAR(20) NOT NULL DEFAULT 'ACTIVE',
    `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 5. Table: face_embeddings
CREATE TABLE IF NOT EXISTS `face_embeddings` (
    `id` INT AUTO_INCREMENT PRIMARY KEY,
    `worker_id` INT NOT NULL,
    `embedding` JSON NOT NULL,
    `model_name` VARCHAR(50) NOT NULL,
    `model_version` VARCHAR(50) NULL,
    `pose_type` VARCHAR(20) NULL COMMENT 'FRONT, LEFT, RIGHT',
    `quality_score` FLOAT NULL,
    `is_active` TINYINT(1) NOT NULL DEFAULT 1,
    `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT `fk_face_embeddings_worker`
        FOREIGN KEY (`worker_id`) REFERENCES `workers` (`id`)
        ON DELETE CASCADE
        ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 6. Table: attendance (Hai đợt trong ngày: CHECK_IN và CHECK_OUT)
CREATE TABLE IF NOT EXISTS `attendance` (
    `id` INT AUTO_INCREMENT PRIMARY KEY,
    `worker_id` INT NOT NULL,
    `work_date` DATE NOT NULL,
    `check_in` DATETIME NULL,
    `check_out` DATETIME NULL,
    `status` VARCHAR(20) NOT NULL DEFAULT 'PRESENT',
    `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT `fk_attendance_worker`
        FOREIGN KEY (`worker_id`) REFERENCES `workers` (`id`)
        ON DELETE CASCADE
        ON UPDATE CASCADE,
    CONSTRAINT `uk_worker_work_date`
        UNIQUE (`worker_id`, `work_date`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 7. Table: attendance_checks (Chi tiết kiểm tra PPE và nhận diện từng lần quét)
CREATE TABLE IF NOT EXISTS `attendance_checks` (
    `id` INT AUTO_INCREMENT PRIMARY KEY,
    `attendance_id` INT NOT NULL,
    `action_type` VARCHAR(20) NOT NULL COMMENT 'CHECK_IN hoặc CHECK_OUT',
    `face_similarity` FLOAT NULL,
    `liveness_score` FLOAT NULL,
    `helmet_detected` TINYINT(1) NULL,
    `vest_detected` TINYINT(1) NULL,
    `helmet_status` VARCHAR(20) NULL COMMENT 'COMPLIANT, NON_COMPLIANT, UNKNOWN',
    `vest_status` VARCHAR(20) NULL COMMENT 'COMPLIANT, NON_COMPLIANT, UNKNOWN',
    `ppe_confidence` FLOAT NULL,
    `result` VARCHAR(20) NOT NULL COMMENT 'PASS, FAIL, UNKNOWN',
    `face_status` VARCHAR(30) NULL COMMENT 'NOT_INTEGRATED, MATCHED, UNKNOWN_FACE, LIVENESS_FAILED',
    `failure_reason` TEXT NULL,
    `work_area` VARCHAR(100) NULL,
    `image_path` VARCHAR(255) NULL,
    `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT `fk_attendance_checks_attendance`
        FOREIGN KEY (`attendance_id`) REFERENCES `attendance` (`id`)
        ON DELETE CASCADE
        ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 8. Table: gate_pass_requests (Quản lý yêu cầu ra ngoài độc lập với 2 đợt chấm công)
CREATE TABLE IF NOT EXISTS `gate_pass_requests` (
    `id` INT AUTO_INCREMENT PRIMARY KEY,
    `worker_id` INT NOT NULL,
    `expected_out_time` DATETIME NOT NULL,
    `expected_in_time` DATETIME NOT NULL,
    `reason` TEXT NOT NULL,
    `status` VARCHAR(20) NOT NULL DEFAULT 'PENDING' COMMENT 'PENDING, APPROVED, REJECTED, OUTSIDE, RETURNED, OVERDUE, CANCELLED',
    `approver_id` INT NULL,
    `actual_out_time` DATETIME NULL,
    `actual_in_time` DATETIME NULL,
    `notes` TEXT NULL,
    `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT `fk_gate_pass_worker`
        FOREIGN KEY (`worker_id`) REFERENCES `workers` (`id`)
        ON DELETE CASCADE
        ON UPDATE CASCADE,
    CONSTRAINT `fk_gate_pass_approver`
        FOREIGN KEY (`approver_id`) REFERENCES `admins` (`id`)
        ON DELETE SET NULL
        ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 9. Table: system_settings (Cấu hình hệ thống)
CREATE TABLE IF NOT EXISTS `system_settings` (
    `key` VARCHAR(50) PRIMARY KEY,
    `value` TEXT NOT NULL,
    `description` VARCHAR(255) NULL,
    `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 10. Table: audit_logs (Nhật ký thao tác và bảo mật)
CREATE TABLE IF NOT EXISTS `audit_logs` (
    `id` INT AUTO_INCREMENT PRIMARY KEY,
    `user_id` INT NULL,
    `username` VARCHAR(50) NOT NULL,
    `role` VARCHAR(20) NOT NULL,
    `action` VARCHAR(50) NOT NULL,
    `target_type` VARCHAR(50) NULL,
    `target_id` VARCHAR(50) NULL,
    `details` TEXT NULL,
    `ip_address` VARCHAR(50) NULL,
    `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    INDEX `idx_audit_logs_user` (`user_id`),
    INDEX `idx_audit_logs_action` (`action`),
    INDEX `idx_audit_logs_created` (`created_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ════════════════════════════════════════════════════════════════════
-- v2.2 — 3D FACE SCAN & ARCFACE ENROLLMENT (thêm mới, không phá bảng cũ)
-- ════════════════════════════════════════════════════════════════════

-- 11. Table: face_scan_sessions (phiên quét khuôn mặt 3D)
CREATE TABLE IF NOT EXISTS `face_scan_sessions` (
    `id` INT AUTO_INCREMENT PRIMARY KEY,
    `scan_id` VARCHAR(40) NOT NULL,
    `worker_id` INT NOT NULL,
    `status` VARCHAR(30) NOT NULL DEFAULT 'SCANNING'
        COMMENT 'SCANNING, SCAN_COMPLETED, PROCESSING, COMPLETED, FAILED, CANCELLED',
    `scan_type` VARCHAR(30) NOT NULL DEFAULT 'RGB_ESTIMATED_MESH'
        COMMENT 'RGB_ESTIMATED_MESH (ước lượng) hoặc DEPTH_SENSOR_MESH (depth thật)',
    `poses_received` JSON NULL,
    `pose_coverage` JSON NULL,
    `frames_accepted` INT NOT NULL DEFAULT 0,
    `frames_rejected` INT NOT NULL DEFAULT 0,
    `landmark_count` INT NULL,
    `vertex_count` INT NULL,
    `triangle_count` INT NULL,
    `quality_score` FLOAT NULL,
    `arcface_status` VARCHAR(30) NOT NULL DEFAULT 'PENDING'
        COMMENT 'PENDING, COMPLETED, UNAVAILABLE, FAILED',
    `arcface_model_version` VARCHAR(50) NULL,
    `embeddings_created` INT NOT NULL DEFAULT 0,
    `resulting_face_status` VARCHAR(30) NULL,
    `created_by` VARCHAR(50) NULL,
    `device_info` JSON NULL,
    `notes` TEXT NULL,
    `error_message` TEXT NULL,
    `storage_dir` VARCHAR(255) NULL,
    `started_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    `completed_at` DATETIME NULL,
    UNIQUE KEY `uk_face_scan_scan_id` (`scan_id`),
    KEY `ix_face_scan_sessions_worker_id` (`worker_id`),
    KEY `ix_face_scan_sessions_status` (`status`),
    CONSTRAINT `fk_face_scan_sessions_worker`
        FOREIGN KEY (`worker_id`) REFERENCES `workers` (`id`)
        ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 12. Table: face_3d_models (file GLB/OBJ/PLY của phiên quét)
CREATE TABLE IF NOT EXISTS `face_3d_models` (
    `id` INT AUTO_INCREMENT PRIMARY KEY,
    `session_id` INT NOT NULL,
    `worker_id` INT NOT NULL,
    `scan_id` VARCHAR(40) NOT NULL,
    `model_format` VARCHAR(10) NOT NULL COMMENT 'GLB, OBJ, PLY, JSON',
    `file_path` VARCHAR(255) NOT NULL,
    `file_size_bytes` INT NULL,
    `vertex_count` INT NULL,
    `triangle_count` INT NULL,
    `point_count` INT NULL,
    `is_primary` TINYINT(1) NOT NULL DEFAULT 0,
    `model_version` VARCHAR(50) NULL,
    `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY `ix_face_3d_models_session_id` (`session_id`),
    KEY `ix_face_3d_models_worker_id` (`worker_id`),
    KEY `ix_face_3d_models_scan_id` (`scan_id`),
    CONSTRAINT `fk_face_3d_models_session`
        FOREIGN KEY (`session_id`) REFERENCES `face_scan_sessions` (`id`)
        ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT `fk_face_3d_models_worker`
        FOREIGN KEY (`worker_id`) REFERENCES `workers` (`id`)
        ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 13. Table: face_consents (đồng ý thu thập dữ liệu sinh trắc học)
CREATE TABLE IF NOT EXISTS `face_consents` (
    `id` INT AUTO_INCREMENT PRIMARY KEY,
    `worker_id` INT NOT NULL,
    `consent_version` VARCHAR(20) NOT NULL DEFAULT '1.0',
    `method` VARCHAR(30) NOT NULL DEFAULT 'HR_WITNESSED',
    `granted_by` VARCHAR(50) NULL,
    `granted_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    `revoked_at` DATETIME NULL,
    `notes` TEXT NULL,
    KEY `ix_face_consents_worker_id` (`worker_id`),
    CONSTRAINT `fk_face_consents_worker`
        FOREIGN KEY (`worker_id`) REFERENCES `workers` (`id`)
        ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
