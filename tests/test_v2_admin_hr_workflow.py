"""
Integration and End-to-End Test Suite for Safe Worker v2 (Admin & HR RBAC, Gate Pass, Attendance 2-Phase Rules).
Kiểm thử toàn diện 12 ca kiểm thử theo yêu cầu:
1. ADMIN đăng nhập và truy cập được dashboard ADMIN.
2. HR đăng nhập và truy cập được dashboard HR.
3. HR không thể truy cập chức năng chỉ dành cho ADMIN (403 Forbidden).
4. Nhân viên CHECK IN thành công (Đạt PPE).
5. Nhân viên CHECK OUT thành công.
6. Hệ thống không tạo thêm đợt chấm công thứ ba hoặc thứ tư.
7. Không ghi nhận CHECK IN trùng lặp ngoài quy tắc hiện có.
8. Không ghi nhận CHECK OUT khi chưa có CHECK IN hợp lệ.
9. HR duyệt và từ chối được yêu cầu ra ngoài.
10. Hệ thống ghi nhận đúng trạng thái yêu cầu ra ngoài (PENDING -> APPROVED -> OUTSIDE -> RETURNED -> OVERDUE).
11. Dashboard hiển thị dữ liệu thực tế từ Database.
12. Các chức năng cũ (quản lý công nhân, YOLO PPE) vẫn hoạt động bình thường.
"""

import sys
import os
from pathlib import Path
import unittest
import base64
from datetime import datetime, date, timedelta

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from fastapi.testclient import TestClient
from backend.app.main import app
from backend.app.database import SessionLocal
from backend.app.models.admin import Admin
from backend.app.models.worker import Worker
from backend.app.models.attendance import Attendance
from backend.app.models.gate_pass import GatePassRequest
from backend.app.services.auth_service import auth_service
from backend.app.repositories.admin_repository import admin_repository
from backend.app.repositories.worker_repository import worker_repository


class TestAdminHRWorkflow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.db = SessionLocal()

        # Đảm bảo có tài khoản ADMIN
        cls.admin_user = admin_repository.get_by_username(cls.db, "admin")
        if not cls.admin_user:
            cls.admin_user = admin_repository.create(
                cls.db,
                username="admin",
                password_hash=auth_service.hash_password("admin123"),
                full_name="Quản trị viên Hệ thống",
                role="ADMIN",
                status="ACTIVE",
            )

        # Đảm bảo có tài khoản HR
        cls.hr_user = admin_repository.get_by_username(cls.db, "hr_test")
        if not cls.hr_user:
            cls.hr_user = admin_repository.create(
                cls.db,
                username="hr_test",
                password_hash=auth_service.hash_password("hr123"),
                full_name="Quản lý Nhân sự Test",
                role="HR",
                status="ACTIVE",
                department_scope="ALL",
            )

        # Đảm bảo có 1 công nhân test
        cls.worker = worker_repository.get_by_worker_code(cls.db, "TEST_WORKER_01")
        if not cls.worker:
            cls.worker = worker_repository.create(
                cls.db,
                worker_code="TEST_WORKER_01",
                full_name="Công Nhân Kiểm Thử",
                department="Khối Thi công Xây dựng",
                work_area="Khu Vực Thi Công Tầng Hầm (Khu A)",
                status="ACTIVE",
            )

        # Reset dữ liệu attendance của worker test trong ngày hôm nay để test sạch sẽ
        today = date.today()
        cls.db.query(Attendance).filter(
            Attendance.worker_id == cls.worker.id,
            Attendance.work_date == today
        ).delete()
        cls.db.commit()

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_01_admin_login_and_dashboard(self):
        """1. ADMIN đăng nhập và truy cập được dashboard ADMIN."""
        res = self.client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["success"])
        self.assertEqual(data["admin"]["role"], "ADMIN")
        token = data["access_token"]

        # Truy cập Admin Dashboard
        dash_res = self.client.get("/api/attendance/admin-dashboard", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(dash_res.status_code, 200)
        dash_data = dash_res.json()
        self.assertIn("total_workers", dash_data)
        self.assertIn("total_hr_accounts", dash_data)

    def test_02_hr_login_and_dashboard(self):
        """2. HR đăng nhập và truy cập được dashboard HR."""
        res = self.client.post("/api/auth/login", json={"username": "hr_test", "password": "hr123"})
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["success"])
        self.assertEqual(data["admin"]["role"], "HR")
        token = data["access_token"]

        # Truy cập HR Dashboard
        dash_res = self.client.get("/api/attendance/hr-dashboard", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(dash_res.status_code, 200)
        dash_data = dash_res.json()
        self.assertIn("managed_workers_count", dash_data)
        self.assertIn("lunch_break_info", dash_data)

    def test_03_hr_cannot_access_admin_only_endpoints(self):
        """3. HR không thể truy cập chức năng chỉ dành cho ADMIN (403 Forbidden)."""
        # Login lấy token HR
        hr_login = self.client.post("/api/auth/login", json={"username": "hr_test", "password": "hr123"}).json()
        hr_token = hr_login["access_token"]
        headers = {"Authorization": f"Bearer {hr_token}"}

        # 3.1: HR cố truy cập quản lý tài khoản (/api/accounts) -> 403
        res1 = self.client.get("/api/accounts", headers=headers)
        self.assertEqual(res1.status_code, 403)
        self.assertIn("chỉ dành cho Quản trị viên", res1.json()["detail"])

        # 3.2: HR cố sửa cấu hình hệ thống (/api/settings) -> 403
        res2 = self.client.put("/api/settings", json={"settings": {"work_start_time": "07:30"}}, headers=headers)
        self.assertEqual(res2.status_code, 403)

        # 3.3: HR cố xem audit logs (/api/audit-logs) -> 403
        res3 = self.client.get("/api/audit-logs", headers=headers)
        self.assertEqual(res3.status_code, 403)

        # 3.4: HR cố xóa công nhân (/api/workers/{id}) -> 403
        res4 = self.client.delete(f"/api/workers/{self.worker.id}", headers=headers)
        self.assertEqual(res4.status_code, 403)

    def test_04_and_05_and_06_and_07_and_08_attendance_two_phase_rules(self):
        """
        4. CHECK IN thành công.
        5. CHECK OUT thành công.
        6. Hệ thống không tạo thêm đợt chấm công thứ ba hoặc thứ tư.
        7. Không ghi nhận CHECK IN trùng lặp.
        8. Không ghi nhận CHECK OUT khi chưa có CHECK IN hợp lệ.
        """
        # Giả lập dummy image base64
        import cv2, base64
        import numpy as np
        from unittest.mock import patch

        dummy = np.zeros((240, 320, 3), dtype=np.uint8)
        _, buf = cv2.imencode(".jpg", dummy)
        b64_str = "data:image/jpeg;base64," + base64.b64encode(buf).decode("utf-8")

        mock_ppe_pass = {
            "overall_status": "PASS",
            "ppe_pass": True,
            "status_message": "Đạt chuẩn an toàn",
            "confidence": 0.95,
            "helmet": True,
            "safety_vest": True,
            "workers": [],
        }

        # TEST 8: CHECK OUT khi CHƯA có CHECK IN hôm nay -> Bị từ chối (400)
        res_checkout_fail = self.client.post("/api/attendance/capture", json={
            "worker_code": self.worker.worker_code,
            "action_type": "CHECK_OUT",
            "image_base64": b64_str
        })
        self.assertEqual(res_checkout_fail.status_code, 400)
        self.assertIn("chưa có lượt CHECK IN", res_checkout_fail.json()["detail"])

        # TEST 4: CHECK IN thành công khi PPE đạt
        with patch("backend.app.services.ppe_detection_service.ppe_detection_service.detect_base64", return_value=mock_ppe_pass):
            res_checkin = self.client.post("/api/attendance/capture", json={
                "worker_code": self.worker.worker_code,
                "action_type": "CHECK_IN",
                "image_base64": b64_str
            })
            self.assertEqual(res_checkin.status_code, 200)
            data_ci = res_checkin.json()
            self.assertTrue(data_ci["success"])
            self.assertIn("Vào ca thành công", data_ci["message"])

        # TEST 7: CHECK IN lại lần 2 trong cùng ngày -> Không trùng lặp, trả về thông báo đã check in
        with patch("backend.app.services.ppe_detection_service.ppe_detection_service.detect_base64", return_value=mock_ppe_pass):
            res_checkin_dup = self.client.post("/api/attendance/capture", json={
                "worker_code": self.worker.worker_code,
                "action_type": "CHECK_IN",
                "image_base64": b64_str
            })
            self.assertEqual(res_checkin_dup.status_code, 200)
            data_dup = res_checkin_dup.json()
            self.assertTrue(data_dup["success"])
            self.assertIn("Không ghi nhận trùng lặp", data_dup["message"])

        # TEST 5: CHECK OUT thành công sau khi đã có CHECK IN
        with patch("backend.app.services.ppe_detection_service.ppe_detection_service.detect_base64", return_value=mock_ppe_pass):
            res_checkout = self.client.post("/api/attendance/capture", json={
                "worker_code": self.worker.worker_code,
                "action_type": "CHECK_OUT",
                "image_base64": b64_str
            })
            self.assertEqual(res_checkout.status_code, 200)
            data_co = res_checkout.json()
            self.assertTrue(data_co["success"])
            self.assertIn("Ra ca thành công", data_co["message"])

        # TEST 6: CHECK OUT lại lần 2 trong ngày -> Không duplicate, thông báo đã ra ca
        with patch("backend.app.services.ppe_detection_service.ppe_detection_service.detect_base64", return_value=mock_ppe_pass):
            res_checkout_dup = self.client.post("/api/attendance/capture", json={
                "worker_code": self.worker.worker_code,
                "action_type": "CHECK_OUT",
                "image_base64": b64_str
            })
            self.assertEqual(res_checkout_dup.status_code, 200)
            data_co_dup = res_checkout_dup.json()
            self.assertTrue(data_co_dup["success"])
            self.assertIn("Không ghi nhận trùng lặp", data_co_dup["message"])

        # Kiểm tra database: Đúng duy nhất 1 bản ghi attendance cho ngày hôm nay
        check_db = SessionLocal()
        today = date.today()
        att_count = check_db.query(Attendance).filter(
            Attendance.worker_id == self.worker.id,
            Attendance.work_date == today
        ).count()
        check_db.close()
        self.assertEqual(att_count, 1, "Chỉ được tồn tại duy nhất 1 bản ghi chấm công trong ngày")

    def test_09_and_10_gate_pass_lifecycle(self):
        """
        9. HR duyệt và từ chối được yêu cầu ra ngoài.
        10. Hệ thống ghi nhận đúng trạng thái yêu cầu ra ngoài:
            PENDING -> APPROVED -> OUTSIDE -> RETURNED -> OVERDUE.
        """
        hr_login = self.client.post("/api/auth/login", json={"username": "hr_test", "password": "hr123"}).json()
        hr_token = hr_login["access_token"]
        headers = {"Authorization": f"Bearer {hr_token}"}

        now = datetime.now()
        # 1. Tạo đơn PENDING
        create_res = self.client.post("/api/gate-pass", json={
            "worker_id": self.worker.id,
            "expected_out_time": now.isoformat(),
            "expected_in_time": (now + timedelta(hours=1)).isoformat(),
            "reason": "Kiểm tra hiện trường ngoài công trường",
            "notes": "Đơn test tự động"
        }, headers=headers)
        self.assertEqual(create_res.status_code, 200)
        req_id = create_res.json()["id"]
        self.assertEqual(create_res.json()["status"], "PENDING")

        # 2. HR Duyệt đơn -> APPROVED
        app_res = self.client.put(f"/api/gate-pass/{req_id}/approve", json={
            "status": "APPROVED",
            "notes": "Đã phê duyệt"
        }, headers=headers)
        self.assertEqual(app_res.status_code, 200)
        self.assertEqual(app_res.json()["status"], "APPROVED")

        # 3. Ghi nhận ra ngoài -> OUTSIDE
        out_res = self.client.put(f"/api/gate-pass/{req_id}/mark-outside", json={
            "notes": "Đã rời cổng trạm"
        }, headers=headers)
        self.assertEqual(out_res.status_code, 200)
        self.assertEqual(out_res.json()["status"], "OUTSIDE")

        # 4. Ghi nhận quay lại -> RETURNED
        ret_res = self.client.put(f"/api/gate-pass/{req_id}/mark-returned", json={
            "notes": "Đã quay về đúng hạn"
        }, headers=headers)
        self.assertEqual(ret_res.status_code, 200)
        self.assertEqual(ret_res.json()["status"], "RETURNED")

        # 5. Kiểm tra OVERDUE: Tạo đơn với expected_in_time trong quá khứ
        past_out = now - timedelta(hours=2)
        past_in  = now - timedelta(hours=1)
        req_overdue = GatePassRequest(
            worker_id=self.worker.id,
            expected_out_time=past_out,
            expected_in_time=past_in,
            reason="Đơn quá hạn mẫu",
            status="APPROVED",
        )
        self.db.add(req_overdue)
        self.db.commit()
        self.db.refresh(req_overdue)

        # Lấy danh sách gate passes để trigger auto_update_overdue
        list_res = self.client.get("/api/gate-pass", headers=headers)
        self.assertEqual(list_res.status_code, 200)

        # Kiểm tra lại đơn vừa tạo trong fresh session
        fresh_db = SessionLocal()
        refreshed_overdue = fresh_db.query(GatePassRequest).filter(GatePassRequest.id == req_overdue.id).first()
        self.assertIsNotNone(refreshed_overdue)
        self.assertEqual(refreshed_overdue.status, "OVERDUE", "Đơn APPROVED quá expected_in_time phải tự chuyển sang OVERDUE")
        fresh_db.close()

    def test_11_dashboard_reflects_actual_db_data(self):
        """11. Dashboard hiển thị dữ liệu thực tế từ Database."""
        admin_login = self.client.post("/api/auth/login", json={"username": "admin", "password": "admin123"}).json()
        token = admin_login["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        res = self.client.get("/api/attendance/admin-dashboard", headers=headers)
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertGreaterEqual(data["total_workers"], 1)
        self.assertGreaterEqual(data["checked_in_count"], 1)
        self.assertGreaterEqual(data["checked_out_count"], 1)

    def test_12_legacy_features_remain_functional(self):
        """12. Các chức năng cũ (quản lý công nhân, departments, PPE detection info) hoạt động bình thường."""
        admin_login = self.client.post("/api/auth/login", json={"username": "admin", "password": "admin123"}).json()
        token = admin_login["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        # 12.1 PPE Info endpoint
        ppe_info = self.client.get("/api/ppe/info")
        self.assertEqual(ppe_info.status_code, 200)

        # 12.2 Departments endpoint
        depts = self.client.get("/api/departments", headers=headers)
        self.assertEqual(depts.status_code, 200)
        self.assertTrue(depts.json()["success"])

        # 12.3 Work Areas endpoint
        areas = self.client.get("/api/work-areas", headers=headers)
        self.assertEqual(areas.status_code, 200)
        self.assertTrue(areas.json()["success"])

    def test_13_hr_register_worker_without_dept_area_pos(self):
        """13. HR đăng ký công nhân không cần phòng ban, khu vực làm việc và chức danh."""
        hr_login = self.client.post("/api/auth/login", json={"username": "hr_demo", "password": "hr123"}).json()
        token = hr_login["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        # Dọn dẹp công nhân test nếu đã tồn tại
        old = worker_repository.get_by_worker_code(self.db, "CN_NO_DEPT_TEST")
        if old:
            if old.face_image and os.path.exists(old.face_image):
                try: os.remove(old.face_image)
                except Exception: pass
            worker_repository.delete(self.db, old)

        # Tạo ảnh JPEG hợp lệ từ PIL (> 100 bytes)
        import io
        from PIL import Image
        buf = io.BytesIO()
        Image.new("RGB", (30, 30), color="blue").save(buf, format="JPEG")
        fake_img = base64.b64encode(buf.getvalue()).decode("utf-8")
        payload = {
            "worker_code": "CN_NO_DEPT_TEST",
            "full_name": "Nguyễn Văn Không Ban",
            "phone": "0987654321",
            "status": "ACTIVE",
            "face_image_base64": f"data:image/jpeg;base64,{fake_img}",
        }

        res = self.client.post("/api/workers", json=payload, headers=headers)
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["success"])
        self.assertIsNone(data["data"]["department"])
        self.assertIsNone(data["data"]["work_area"])
        self.assertIsNone(data["data"]["position"])

        # Dọn dẹp sau khi test
        created = worker_repository.get_by_worker_code(self.db, "CN_NO_DEPT_TEST")
        if created:
            if created.face_image and os.path.exists(created.face_image):
                try: os.remove(created.face_image)
                except Exception: pass
            worker_repository.delete(self.db, created)


if __name__ == "__main__":
    unittest.main(verbosity=2)
