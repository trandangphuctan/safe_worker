"""
Bộ kiểm thử tích hợp cho Safe Worker v2.1 (sử dụng SQLite in-memory + FastAPI TestClient).
Kiểm thử toàn diện:
1. RBAC & chặn bypass department_scope cho HR trên workers, attendance, gate_pass.
2. Lưu đầy đủ AttendanceCheck kể cả khi CHECK_IN FAIL/UNKNOWN và trích xuất đúng ppe_confidence.
3. Cooldown backend chống spam capture liên tiếp.
4. Quy trình chuẩn bị Face Registration 3 góc (FRONT/LEFT/RIGHT), giữ nguyên dữ liệu cũ khi đăng ký lại lỗi.
5. Admin Dashboard KPIs, PPE Monitoring Logs, Face Recognition Logs (Phase 2 ready), Reports & Export CSV/XLSX.
6. Giao diện login Admin/HR không còn lộ mật khẩu mặc định; Home không còn menu quản trị.
"""

import base64
import io
import os
import sys
import unittest
import zipfile
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from streamlit.testing.v1 import AppTest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.database import Base, get_db
from backend.app.main import app
from backend.app.models.attendance import Attendance
from backend.app.models.attendance_check import AttendanceCheck
from backend.app.models.department import Department
from backend.app.models.work_area import WorkArea
from backend.app.models.worker import Worker
from backend.app.repositories.admin_repository import admin_repository
from backend.app.routers.attendance import clear_capture_cooldown
from backend.app.services.auth_service import auth_service


def _make_jpeg_b64(width: int = 320, height: int = 240, textured: bool = True) -> str:
    img = np.full((height, width, 3), 128, dtype=np.uint8)
    if textured:
        cv2.rectangle(img, (40, 40), (width - 40, height - 40), (220, 220, 220), 3)
        cv2.circle(img, (width // 2, height // 2), min(width, height) // 4, (50, 180, 240), 2)
    _, buf = cv2.imencode(".jpg", img)
    return "data:image/jpeg;base64," + base64.b64encode(buf).decode("utf-8")


class TestV21RBACAndFeatures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(bind=cls.engine)
        cls.TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=cls.engine)

        def override_get_db():
            db = cls.TestingSessionLocal()
            try:
                yield db
            finally:
                db.close()

        cls._prev_override = app.dependency_overrides.get(get_db)
        app.dependency_overrides[get_db] = override_get_db
        cls.client = TestClient(app)

        db = cls.TestingSessionLocal()
        try:
            admin_repository.create(
                db,
                username="admin_v21",
                password_hash=auth_service.hash_password("admin123"),
                full_name="Admin V21",
                role="ADMIN",
                status="ACTIVE",
                department_scope="ALL",
            )
            admin_repository.create(
                db,
                username="hr_xd",
                password_hash=auth_service.hash_password("hr123456"),
                full_name="HR Xây dựng",
                role="HR",
                status="ACTIVE",
                department_scope="Xây dựng",
            )
            admin_repository.create(
                db,
                username="hr_all",
                password_hash=auth_service.hash_password("hr123456"),
                full_name="HR Toàn quyền",
                role="HR",
                status="ACTIVE",
                department_scope="ALL",
            )
            db.add_all([
                Department(code="XD", name="Xây dựng", status="ACTIVE"),
                Department(code="CK", name="Cơ khí", status="ACTIVE"),
                WorkArea(code="KVA", name="Khu A", risk_level="HIGH", status="ACTIVE"),
            ])
            w1 = Worker(
                worker_code="CN_XD_01",
                full_name="Nguyễn Văn Xây",
                department="Xây dựng",
                work_area="Khu A",
                status="ACTIVE",
                face_registration_status="NOT_REGISTERED",
            )
            w2 = Worker(
                worker_code="CN_CK_01",
                full_name="Trần Văn Cơ",
                department="Cơ khí",
                work_area="Khu A",
                status="ACTIVE",
                face_registration_status="REGISTERED",
                face_embedding="[0.1, 0.2]",
            )
            db.add_all([w1, w2])
            db.commit()
            cls.w1_id = w1.id
            cls.w2_id = w2.id
        finally:
            db.close()

        cls.admin_token = cls.client.post("/api/auth/login", json={"username": "admin_v21", "password": "admin123"}).json()["access_token"]
        cls.hr_xd_token = cls.client.post("/api/auth/login", json={"username": "hr_xd", "password": "hr123456"}).json()["access_token"]
        cls.hr_all_token = cls.client.post("/api/auth/login", json={"username": "hr_all", "password": "hr123456"}).json()["access_token"]

    @classmethod
    def tearDownClass(cls):
        if cls._prev_override is not None:
            app.dependency_overrides[get_db] = cls._prev_override
        else:
            app.dependency_overrides.pop(get_db, None)
        Base.metadata.drop_all(bind=cls.engine)

    def test_01_hr_department_scope_strict_enforcement(self):
        headers = {"Authorization": f"Bearer {self.hr_xd_token}"}

        # 1. HR scoped vào Xây dựng truyền ?department=Cơ khí -> 403
        r_bypass = self.client.get("/api/workers?department=C%C6%A1%20kh%C3%AD", headers=headers)
        self.assertEqual(r_bypass.status_code, 403)

        # 2. HR không truyền department -> chỉ thấy CN_XD_01
        r_list = self.client.get("/api/workers", headers=headers)
        self.assertEqual(r_list.status_code, 200)
        codes = [w["worker_code"] for w in r_list.json()["data"]]
        self.assertEqual(codes, ["CN_XD_01"])

        # 3. HR xem/sửa công nhân phòng ban khác -> 403
        self.assertEqual(self.client.get(f"/api/workers/{self.w2_id}", headers=headers).status_code, 403)
        self.assertEqual(self.client.put(f"/api/workers/{self.w2_id}", json={"full_name": "Hack"}, headers=headers).status_code, 403)

        # 4. HR tạo gate pass cho công nhân phòng ban khác -> 403
        now = datetime.now()
        r_gp = self.client.post(
            "/api/gate-pass",
            json={
                "worker_code": "CN_CK_01",
                "reason": "Việc riêng",
                "expected_out_time": now.isoformat(),
                "expected_in_time": (now + timedelta(hours=1)).isoformat(),
            },
            headers=headers,
        )
        self.assertEqual(r_gp.status_code, 403)

        # 5. HR lọc lịch sử chấm công bằng ?department=Cơ khí -> 403
        self.assertEqual(self.client.get("/api/attendance/history?department=C%C6%A1%20kh%C3%AD", headers=headers).status_code, 403)

    def test_02_ppe_fail_logs_recorded_and_cooldown_enforced(self):
        img_b64 = _make_jpeg_b64()
        clear_capture_cooldown()

        mock_fail = {
            "overall_status": "FAIL",
            "ppe_pass": False,
            "status_message": "PPE: KHÔNG ĐẠT",
            "helmet": False,
            "safety_vest": True,
            "helmet_status": "NON_COMPLIANT",
            "vest_status": "COMPLIANT",
            "workers": [{"confidence": {"helmet": 0.0, "vest": 0.88, "person": 0.92}, "reasons": ["NO_HELMET_DETECTED"]}],
        }
        with patch("backend.app.routers.attendance.ppe_detection_service.detect_base64", return_value=mock_fail):
            res1 = self.client.post("/api/attendance/capture", json={"worker_code": "CN_XD_01", "action_type": "CHECK_IN", "image_base64": img_b64})
            self.assertEqual(res1.status_code, 200)
            d1 = res1.json()
            self.assertFalse(d1["success"])
            self.assertEqual(d1["overall_status"], "FAIL")
            self.assertEqual(d1["helmet_status"], "NON_COMPLIANT")
            self.assertEqual(d1["vest_status"], "COMPLIANT")
            self.assertAlmostEqual(d1["ppe_confidence"], 0.9, places=2)

            # Spam ngay lần 2 trong < 5s -> cooldown backend kích hoạt
            res_cd = self.client.post("/api/attendance/capture", json={"worker_code": "CN_XD_01", "action_type": "CHECK_IN", "image_base64": img_b64})
            self.assertEqual(res_cd.status_code, 200)
            self.assertFalse(res_cd.json()["success"])
            self.assertTrue(res_cd.json()["cooldown_active"])

        # Kiểm tra DB vẫn chưa coi là đã CHECK_IN (check_in is None) nhưng đã có log AttendanceCheck
        db = self.TestingSessionLocal()
        try:
            att = db.query(Attendance).filter(Attendance.worker_id == self.w1_id).first()
            self.assertIsNotNone(att)
            self.assertIsNone(att.check_in)
            chks = db.query(AttendanceCheck).filter(AttendanceCheck.attendance_id == att.id).all()
            self.assertEqual(len(chks), 1)
            self.assertEqual(chks[0].result, "FAIL")
            self.assertEqual(chks[0].helmet_status, "NON_COMPLIANT")
            self.assertEqual(chks[0].vest_status, "COMPLIANT")
            self.assertIsNotNone(chks[0].ppe_confidence)
        finally:
            db.close()

        # Vẫn chưa được CHECK_OUT vì chưa có CHECK_IN hợp lệ
        r_out_block = self.client.post("/api/attendance/capture", json={"worker_code": "CN_XD_01", "action_type": "CHECK_OUT", "image_base64": img_b64})
        self.assertEqual(r_out_block.status_code, 400)

        # Reset cooldown rồi thử CHECK_IN với PPE PASS -> thành công!
        clear_capture_cooldown()
        mock_pass = {
            "overall_status": "PASS",
            "ppe_pass": True,
            "status_message": "PPE: ĐẠT",
            "helmet": True,
            "safety_vest": True,
            "helmet_status": "COMPLIANT",
            "vest_status": "COMPLIANT",
            "workers": [{"confidence": {"helmet": 0.91, "vest": 0.89, "person": 0.95}, "reasons": []}],
        }
        with patch("backend.app.routers.attendance.ppe_detection_service.detect_base64", return_value=mock_pass):
            res_ok = self.client.post("/api/attendance/capture", json={"worker_code": "CN_XD_01", "action_type": "CHECK_IN", "image_base64": img_b64})
            self.assertEqual(res_ok.status_code, 200)
            self.assertTrue(res_ok.json()["success"])

    def test_03_face_registration_prep_and_re_register_preservation(self):
        hr_headers = {"Authorization": f"Bearer {self.hr_all_token}"}
        good_b64 = _make_jpeg_b64(320, 240, textured=True)
        tiny_b64 = _make_jpeg_b64(80, 60, textured=True)

        # 1. Chuẩn bị 3 góc hợp lệ cho CN_XD_01 -> REGISTERING (không giả lập REGISTERED!)
        res_ok = self.client.post(
            f"/api/workers/{self.w1_id}/face-registration/prepare",
            json={
                "is_re_register": False,
                "frames": [
                    {"pose_type": "FRONT", "image_base64": good_b64},
                    {"pose_type": "LEFT", "image_base64": good_b64},
                    {"pose_type": "RIGHT", "image_base64": good_b64},
                ],
            },
            headers=hr_headers,
        )
        self.assertEqual(res_ok.status_code, 200)
        body = res_ok.json()
        self.assertTrue(body["success"])
        self.assertEqual(body["face_registration_status"], "REGISTERING")
        self.assertFalse(body["arcface_integrated"])

        # 2. Đăng ký lại thất bại cho CN_CK_01 (đang REGISTERED & có embedding cũ) -> giữ nguyên REGISTERED + embedding cũ!
        res_fail = self.client.post(
            f"/api/workers/{self.w2_id}/face-registration/prepare",
            json={
                "is_re_register": True,
                "frames": [
                    {"pose_type": "FRONT", "image_base64": tiny_b64},
                    {"pose_type": "LEFT", "image_base64": good_b64},
                    {"pose_type": "RIGHT", "image_base64": good_b64},
                ],
            },
            headers=hr_headers,
        )
        self.assertEqual(res_fail.status_code, 200)
        b2 = res_fail.json()
        self.assertFalse(b2["success"])
        self.assertTrue(b2["preserved_existing_biometrics"])
        self.assertEqual(b2["face_registration_status"], "REGISTERED")

        db = self.TestingSessionLocal()
        try:
            w2 = db.query(Worker).filter(Worker.id == self.w2_id).first()
            self.assertEqual(w2.face_embedding, "[0.1, 0.2]")
            self.assertEqual(w2.face_registration_status, "REGISTERED")
        finally:
            db.close()

    def test_04_admin_monitoring_face_logs_and_reports_export(self):
        adm_headers = {"Authorization": f"Bearer {self.admin_token}"}
        hr_headers = {"Authorization": f"Bearer {self.hr_all_token}"}

        # 1. Admin Dashboard KPIs
        r_dash = self.client.get("/api/attendance/admin-dashboard", headers=adm_headers)
        self.assertEqual(r_dash.status_code, 200)
        dash = r_dash.json()
        for k in ("ppe_pass_rate", "ppe_fail_rate", "ppe_unknown_rate", "on_time_count", "late_count", "failed_attendance_count"):
            self.assertIn(k, dash)

        # 2. HR Summary
        r_sum = self.client.get("/api/workers/summary", headers=hr_headers)
        self.assertEqual(r_sum.status_code, 200)
        self.assertIn("face_not_registered", r_sum.json())

        # 3. PPE Logs
        r_ppe = self.client.get("/api/attendance/ppe-logs", headers=adm_headers)
        self.assertEqual(r_ppe.status_code, 200)
        self.assertGreaterEqual(r_ppe.json()["total"], 1)

        # 4. Face Logs (placeholder sạch, không giả)
        r_face = self.client.get("/api/attendance/face-logs", headers=adm_headers)
        self.assertEqual(r_face.status_code, 200)
        self.assertFalse(r_face.json()["arcface_integrated"])
        self.assertEqual(self.client.get("/api/attendance/face-logs", headers=hr_headers).status_code, 403)

        # 5. Reports & Export CSV + XLSX
        r_rep = self.client.get("/api/attendance/reports?group_by=department", headers=adm_headers)
        self.assertEqual(r_rep.status_code, 200)
        r_csv = self.client.get("/api/attendance/reports/export?group_by=day&format=csv", headers=adm_headers)
        self.assertEqual(r_csv.status_code, 200)
        self.assertIn("text/csv", r_csv.headers["content-type"])

        r_xlsx = self.client.get("/api/attendance/reports/export?group_by=day&format=xlsx", headers=adm_headers)
        self.assertEqual(r_xlsx.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(r_xlsx.content)) as zf:
            self.assertIn("xl/worksheets/sheet1.xml", zf.namelist())

    def test_05_frontend_home_and_portals_security(self):
        with patch("frontend.api_client.check_backend_health", return_value=(True, "OK")):
            home_app = AppTest.from_file(str(PROJECT_ROOT / "frontend/Home.py")).run(timeout=15)
            self.assertEqual(len(home_app.exception), 0)
            # Home không được lộ link quản trị Admin/HR
            self.assertEqual(len(home_app.get("page_link")), 0)

            admin_app = AppTest.from_file(str(PROJECT_ROOT / "frontend/pages/admin.py")).run(timeout=15)
            self.assertEqual(len(admin_app.exception), 0)
            all_text = " ".join(c.value for c in admin_app.caption)
            self.assertNotIn("admin123", all_text)
            self.assertNotIn("hr123", all_text)

            hr_app = AppTest.from_file(str(PROJECT_ROOT / "frontend/pages/hr.py")).run(timeout=15)
            self.assertEqual(len(hr_app.exception), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
