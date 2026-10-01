"""
Migration: Add face_embedding column to workers table.

Chạy script này một lần duy nhất để cập nhật database đã tồn tại.
Nếu cột đã tồn tại, script sẽ bỏ qua (không báo lỗi).

Usage:
    cd d:/DA1/demo_safe_worker
    python database/migrate_add_face_embedding.py
"""

import sys
import os
from pathlib import Path

# Thêm project root vào sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.config import settings

try:
    import pymysql
except ImportError:
    print("[ERROR] Thiếu thư viện pymysql. Chạy: pip install pymysql")
    sys.exit(1)


def run_migration():
    print(f"[*] Đang kết nối đến database: {settings.DB_HOST}:{settings.DB_PORT}/{settings.DB_NAME}")

    try:
        conn = pymysql.connect(
            host=settings.DB_HOST,
            port=settings.DB_PORT,
            user=settings.DB_USER,
            password=settings.DB_PASSWORD,
            database=settings.DB_NAME,
            charset="utf8mb4"
        )
        cursor = conn.cursor()

        # Kiểm tra cột face_embedding đã tồn tại chưa
        cursor.execute("""
            SELECT COUNT(*)
            FROM information_schema.COLUMNS
            WHERE TABLE_SCHEMA = %s
              AND TABLE_NAME = 'workers'
              AND COLUMN_NAME = 'face_embedding'
        """, (settings.DB_NAME,))
        (exists,) = cursor.fetchone()

        if exists:
            print("[✓] Cột face_embedding đã tồn tại trong bảng workers. Bỏ qua migration.")
        else:
            cursor.execute("""
                ALTER TABLE `workers`
                ADD COLUMN `face_embedding` LONGTEXT NULL
                COMMENT 'ArcFace embedding vector (JSON string). NULL until Phase 2 integration.'
                AFTER `face_image`
            """)
            conn.commit()
            print("[✓] Đã thêm cột face_embedding vào bảng workers thành công!")

        # Kiểm tra kết quả
        cursor.execute("DESCRIBE workers")
        columns = [row[0] for row in cursor.fetchall()]
        print(f"[*] Cấu trúc bảng workers hiện tại: {columns}")

        cursor.close()
        conn.close()
        print("[✓] Migration hoàn tất!")

    except pymysql.err.OperationalError as e:
        print(f"[ERROR] Không thể kết nối database: {e}")
        print(f"  → Kiểm tra .env: DB_HOST={settings.DB_HOST}, DB_PORT={settings.DB_PORT}, DB_NAME={settings.DB_NAME}")
        sys.exit(1)
    except Exception as e:
        print(f"[ERROR] Lỗi migration: {e}")
        sys.exit(1)


if __name__ == "__main__":
    run_migration()
