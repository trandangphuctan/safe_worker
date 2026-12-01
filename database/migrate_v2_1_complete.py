"""
Migration script v2.1: Mở rộng schema không phá hủy dữ liệu cho Face Registration Prep,
PPE 3 trạng thái trong attendance_checks, và chuẩn bị kiến trúc ArcFace Phase 2.
Idempotent: có thể chạy lại nhiều lần mà không gây lỗi hoặc mất dữ liệu.
"""

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from sqlalchemy import text
from backend.app.database import engine


def _existing_columns(conn, table_name: str) -> list[str]:
    rows = conn.execute(text(f"SHOW COLUMNS FROM `{table_name}`")).fetchall()
    return [row[0] for row in rows]


def _add_column_if_missing(conn, table: str, column: str, definition: str) -> None:
    cols = _existing_columns(conn, table)
    if column not in cols:
        print(f"[+] Thêm cột `{column}` vào bảng `{table}`...")
        conn.execute(text(f"ALTER TABLE `{table}` ADD COLUMN `{column}` {definition}"))


def migrate() -> None:
    print("[*] Bắt đầu migration Safe Worker v2.1...")
    with engine.connect() as conn:
        # 1. Mở rộng bảng workers cho quy trình đăng ký khuôn mặt (đảm bảo cả cột từ migration cũ nếu chưa chạy)
        _add_column_if_missing(
            conn,
            "workers",
            "face_embedding",
            "LONGTEXT NULL COMMENT 'ArcFace embedding vector (JSON string).'",
        )
        _add_column_if_missing(
            conn,
            "workers",
            "face_registration_status",
            "VARCHAR(30) NOT NULL DEFAULT 'NOT_REGISTERED'",
        )
        _add_column_if_missing(
            conn,
            "workers",
            "face_registered_at",
            "DATETIME NULL",
        )
        _add_column_if_missing(
            conn,
            "workers",
            "face_registration_notes",
            "TEXT NULL",
        )

        # 2. Mở rộng bảng face_embeddings chuẩn bị Phase 2 ArcFace
        _add_column_if_missing(
            conn,
            "face_embeddings",
            "model_version",
            "VARCHAR(50) NULL",
        )
        _add_column_if_missing(
            conn,
            "face_embeddings",
            "pose_type",
            "VARCHAR(20) NULL",
        )
        _add_column_if_missing(
            conn,
            "face_embeddings",
            "quality_score",
            "FLOAT NULL",
        )
        _add_column_if_missing(
            conn,
            "face_embeddings",
            "is_active",
            "TINYINT(1) NOT NULL DEFAULT 1",
        )

        # 3. Mở rộng bảng attendance_checks lưu chi tiết PPE 3 trạng thái & Face log
        _add_column_if_missing(
            conn,
            "attendance_checks",
            "helmet_status",
            "VARCHAR(20) NULL",
        )
        _add_column_if_missing(
            conn,
            "attendance_checks",
            "vest_status",
            "VARCHAR(20) NULL",
        )
        _add_column_if_missing(
            conn,
            "attendance_checks",
            "face_status",
            "VARCHAR(30) NULL",
        )
        _add_column_if_missing(
            conn,
            "attendance_checks",
            "failure_reason",
            "TEXT NULL",
        )
        _add_column_if_missing(
            conn,
            "attendance_checks",
            "work_area",
            "VARCHAR(100) NULL",
        )

        # 4. Bổ sung cấu hình cooldown chống chấm công lặp ở kiosk nếu chưa có
        conn.execute(
            text(
                """
                INSERT INTO `system_settings` (`key`, `value`, `description`)
                VALUES (:k, :v, :d)
                ON DUPLICATE KEY UPDATE `description` = VALUES(`description`)
                """
            ),
            {
                "k": "capture_cooldown_seconds",
                "v": "5",
                "d": "Thời gian chờ tối thiểu giữa hai lần quét cùng công nhân tại kiosk (giây)",
            },
        )
        conn.commit()
    print("[*] Migration Safe Worker v2.1 hoàn tất!")


if __name__ == "__main__":
    migrate()
