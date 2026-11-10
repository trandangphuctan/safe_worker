"""
Migration script: Nâng cấp cơ sở dữ liệu Safe Worker lên v2 (Hỗ trợ Admin & HR RBAC, Work Areas, Departments, Gate Pass, Settings, Audit Logs).
Bảo toàn 100% dữ liệu cũ trong các bảng: admins, workers, attendance, attendance_checks, face_embeddings.
"""

import sys
from pathlib import Path

# Add project root to path
ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from sqlalchemy import text
from backend.app.database import engine

def migrate():
    print("[*] Bắt đầu migration cơ sở dữ liệu Safe Worker...")
    with engine.connect() as conn:
        # 1. Cập nhật bảng `admins` thành hỗ trợ vai trò (role), trạng thái (status), thông tin phụ
        # Kiểm tra xem các cột đã tồn tại chưa
        result = conn.execute(text("SHOW COLUMNS FROM `admins`"))
        existing_cols = [row[0] for row in result.fetchall()]
        print(f"[*] Cột hiện tại trong admins: {existing_cols}")

        if "role" not in existing_cols:
            print("[+] Thêm cột `role` vào bảng `admins`...")
            conn.execute(text("ALTER TABLE `admins` ADD COLUMN `role` VARCHAR(20) NOT NULL DEFAULT 'ADMIN' AFTER `full_name`"))

        if "status" not in existing_cols:
            print("[+] Thêm cột `status` vào bảng `admins`...")
            conn.execute(text("ALTER TABLE `admins` ADD COLUMN `status` VARCHAR(20) NOT NULL DEFAULT 'ACTIVE' AFTER `role`"))

        if "department_scope" not in existing_cols:
            print("[+] Thêm cột `department_scope` vào bảng `admins`...")
            conn.execute(text("ALTER TABLE `admins` ADD COLUMN `department_scope` VARCHAR(255) NULL DEFAULT 'ALL' AFTER `status`"))

        if "email" not in existing_cols:
            print("[+] Thêm cột `email` vào bảng `admins`...")
            conn.execute(text("ALTER TABLE `admins` ADD COLUMN `email` VARCHAR(100) NULL AFTER `department_scope`"))

        if "phone" not in existing_cols:
            print("[+] Thêm cột `phone` vào bảng `admins`...")
            conn.execute(text("ALTER TABLE `admins` ADD COLUMN `phone` VARCHAR(20) NULL AFTER `email`"))

        if "updated_at" not in existing_cols:
            print("[+] Thêm cột `updated_at` vào bảng `admins`...")
            conn.execute(text("ALTER TABLE `admins` ADD COLUMN `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP AFTER `created_at`"))

        # Cập nhật admin mặc định nếu role chưa gán
        conn.execute(text("UPDATE `admins` SET `role` = 'ADMIN', `status` = 'ACTIVE' WHERE `role` IS NULL OR `role` = ''"))

        # 2. Bảng departments (Phòng ban / Bộ phận)
        print("[+] Kiểm tra/Tạo bảng `departments`...")
        conn.execute(text("""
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
        """))

        # 3. Bảng work_areas (Khu vực làm việc)
        print("[+] Kiểm tra/Tạo bảng `work_areas`...")
        conn.execute(text("""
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
        """))

        # Thêm cột work_area_id vào bảng workers nếu chưa có
        w_cols = [row[0] for row in conn.execute(text("SHOW COLUMNS FROM `workers`")).fetchall()]
        if "work_area" not in w_cols:
            print("[+] Thêm cột `work_area` vào bảng `workers`...")
            conn.execute(text("ALTER TABLE `workers` ADD COLUMN `work_area` VARCHAR(100) NULL AFTER `department`"))

        # 4. Bảng gate_pass_requests (Yêu cầu ra ngoài trong giờ làm việc)
        print("[+] Kiểm tra/Tạo bảng `gate_pass_requests`...")
        conn.execute(text("""
        CREATE TABLE IF NOT EXISTS `gate_pass_requests` (
            `id` INT AUTO_INCREMENT PRIMARY KEY,
            `worker_id` INT NOT NULL,
            `expected_out_time` DATETIME NOT NULL,
            `expected_in_time` DATETIME NOT NULL,
            `reason` TEXT NOT NULL,
            `status` VARCHAR(20) NOT NULL DEFAULT 'PENDING',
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
        """))

        # 5. Bảng system_settings (Cấu hình hệ thống: giờ làm việc, giờ nghỉ trưa,...)
        print("[+] Kiểm tra/Tạo bảng `system_settings`...")
        conn.execute(text("""
        CREATE TABLE IF NOT EXISTS `system_settings` (
            `key` VARCHAR(50) PRIMARY KEY,
            `value` TEXT NOT NULL,
            `description` VARCHAR(255) NULL,
            `updated_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
        """))

        # Khởi tạo cài đặt mặc định nếu chưa có
        default_settings = [
            ("work_start_time", "08:00", "Giờ bắt đầu ca làm việc buổi sáng (HH:MM)"),
            ("work_end_time", "17:00", "Giờ kết thúc ca làm việc (HH:MM)"),
            ("lunch_break_start", "12:00", "Giờ bắt đầu nghỉ trưa (HH:MM)"),
            ("lunch_break_end", "13:00", "Giờ kết thúc nghỉ trưa (HH:MM)"),
            ("late_grace_period_mins", "15", "Thời gian cho phép trễ không phạt (phút)"),
            ("face_match_threshold", "0.5", "Ngưỡng nhận diện khuôn mặt"),
            ("ppe_confidence_threshold", "0.5", "Ngưỡng tin cậy đồ bảo hộ"),
        ]
        for key, val, desc in default_settings:
            conn.execute(text("""
                INSERT INTO `system_settings` (`key`, `value`, `description`)
                VALUES (:k, :v, :d)
                ON DUPLICATE KEY UPDATE `description` = VALUES(`description`)
            """), {"k": key, "v": val, "d": desc})

        # 6. Bảng audit_logs (Nhật ký hoạt động và bảo mật)
        print("[+] Kiểm tra/Tạo bảng `audit_logs`...")
        conn.execute(text("""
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
        """))

        # Seed các phòng ban mặc định nếu bảng rỗng
        dept_count = conn.execute(text("SELECT COUNT(*) FROM `departments`")).scalar()
        if dept_count == 0:
            print("[+] Khởi tạo danh mục phòng ban ban đầu...")
            depts = [
                ("XD", "Khối Thi công Xây dựng", "Kỹ sư trưởng", "Thi công trực tiếp tại công trường"),
                ("CK", "Tổ Cơ điện & Cơ khí", "Tổ trưởng cơ khí", "Lắp ráp và bảo trì máy móc công trình"),
                ("AT", "Ban An toàn Lao động (HSE)", "Chuyên viên HSE", "Giám sát an toàn lao động và bảo hộ PPE"),
                ("HC", "Phòng Hành chính - Nhân sự", "Trưởng phòng HC-NS", "Quản lý nhân sự và điều phối công việc"),
            ]
            for c, n, m, d in depts:
                conn.execute(text("INSERT INTO `departments` (`code`, `name`, `manager_name`, `description`) VALUES (:c, :n, :m, :d)"),
                             {"c": c, "n": n, "m": m, "d": d})

        # Seed các khu vực làm việc mặc định nếu bảng rỗng
        area_count = conn.execute(text("SELECT COUNT(*) FROM `work_areas`")).scalar()
        if area_count == 0:
            print("[+] Khởi tạo khu vực làm việc ban đầu...")
            areas = [
                ("KV-A", "Khu Vực Thi Công Tầng Hầm (Khu A)", "HIGH", "Yêu cầu nghiêm ngặt 100% Mũ & Áo phản quang"),
                ("KV-B", "Khu Vực Kết Cấu Khung Thép (Khu B)", "HIGH", "Khu vực trên cao và nâng hạ"),
                ("KV-C", "Khu Vực Kho Vật Liệu & Xưởng Gia Công (Khu C)", "MEDIUM", "Khu vực tập kết vật liệu công trình"),
                ("KV-VP", "Khu Vực Văn Phòng Điều Hành Công Trường", "LOW", "Văn phòng chỉ huy và họp kỹ thuật"),
            ]
            for c, n, r, d in areas:
                conn.execute(text("INSERT INTO `work_areas` (`code`, `name`, `risk_level`, `description`) VALUES (:c, :n, :r, :d)"),
                             {"c": c, "n": n, "r": r, "d": d})

        conn.commit()
        print("[✓] Migration hoàn thành thành công!")

if __name__ == "__main__":
    migrate()

