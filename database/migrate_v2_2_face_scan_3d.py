"""
Migration v2.2 — Quét khuôn mặt 3D + ArcFace enrollment (Safe Worker System v2.1).

Tạo mới 3 bảng, KHÔNG sửa/xóa bảng cũ:
    - face_scan_sessions
    - face_3d_models
    - face_consents

Đồng thời mở rộng `face_embeddings` (nếu thiếu) để lưu embedding theo góc quét:
    scan_id, frame_index, aligned_path

Idempotent: chạy lại nhiều lần không lỗi, không mất dữ liệu.

Usage:
    python database/migrate_v2_2_face_scan_3d.py
"""

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from sqlalchemy import text  # noqa: E402

from backend.app.database import engine  # noqa: E402


DDL_STATEMENTS = [
    # 1. Phiên quét khuôn mặt 3D
    """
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
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    # 2. File mô hình 3D
    """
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
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    # 3. Đồng ý sinh trắc học
    """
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
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
]


def _existing_columns(conn, table_name: str) -> list[str]:
    rows = conn.execute(text(f"SHOW COLUMNS FROM `{table_name}`")).fetchall()
    return [row[0] for row in rows]


def _add_column_if_missing(conn, table: str, column: str, definition: str) -> None:
    if column not in _existing_columns(conn, table):
        print(f"[+] Thêm cột `{column}` vào bảng `{table}`...")
        conn.execute(text(f"ALTER TABLE `{table}` ADD COLUMN `{column}` {definition}"))


def migrate() -> None:
    print("[*] Bắt đầu migration Safe Worker v2.2 (3D face scan)...")
    with engine.connect() as conn:
        for ddl in DDL_STATEMENTS:
            conn.execute(text(ddl))
        print("[+] Đã đảm bảo 3 bảng: face_scan_sessions, face_3d_models, face_consents")

        # Mở rộng face_embeddings để truy vết embedding theo phiên quét / góc / frame
        _add_column_if_missing(conn, "face_embeddings", "scan_id", "VARCHAR(40) NULL")
        _add_column_if_missing(conn, "face_embeddings", "frame_index", "INT NULL")
        _add_column_if_missing(conn, "face_embeddings", "aligned_path", "VARCHAR(255) NULL")

        # Đánh dấu trạng thái mới trong comment cột (không đổi kiểu dữ liệu)
        try:
            conn.execute(
                text(
                    "ALTER TABLE `workers` MODIFY COLUMN `face_registration_status` "
                    "VARCHAR(30) NOT NULL DEFAULT 'NOT_REGISTERED' "
                    "COMMENT 'NOT_REGISTERED, SCANNING, SCAN_COMPLETED, PROCESSING, "
                    "REGISTERED, WAITING_FOR_MODEL, REGISTRATION_FAILED, REGISTERING (legacy)'"
                )
            )
        except Exception as exc:  # pragma: no cover - chỉ là metadata
            print(f"[!] Bỏ qua cập nhật comment cột face_registration_status: {exc}")

        conn.commit()
    print("[*] Migration Safe Worker v2.2 hoàn tất!")


if __name__ == "__main__":
    migrate()
