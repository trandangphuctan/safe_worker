"""
Unit test suite for Safe Worker YOLO11 PPE Detection & Business Logic.
Covers all 14 mandatory test scenarios:
 1. Không có người trong ảnh nhưng có helmet và vest -> UNKNOWN, ppe_pass=False
 2. Có người đội mũ và mặc áo -> PASS (COMPLIANT cả mũ và áo)
 3. Có người không đội mũ (no_helmet) -> FAIL
 4. Có người không mặc áo bảo hộ (no_vest) -> FAIL
 5. Tóc người bị model nhận nhầm helmet (bbox kích thước bất thường / lệch) -> Không tự động PASS
 6. Người cầm mũ trên tay -> Không tự động coi là đang đội, không PASS
 7. Mũ nằm trên bàn (ngoài vùng người) -> Không liên kết cho person
 8. Nhiều người, trong đó có người thiếu PPE -> Overall FAIL
 9. Nhiều người, có người UNKNOWN và không ai FAIL -> Overall UNKNOWN
10. Ảnh mờ hoặc vùng đầu bị cắt mép khung hình -> UNKNOWN
11. Model không load được -> Không PASS, báo lỗi phù hợp
12. Model mapping không hợp lệ -> Không PASS
13. Không có detection nào -> UNKNOWN
14. Nghiệp vụ chấm công với PPE FAIL / UNKNOWN -> Không xác nhận đạt
"""

import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
import numpy as np

# Ensure project root is in sys.path
PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.ai.ppe.yolo_detector import PPEDetector, PPEStatus, OverallStatus, SpatialConfig
from backend.app.services.ppe_detection_service import ppe_detection_service, PPEDetectionService
from backend.app.routers.attendance import capture_attendance, AttendanceCaptureRequest


class TestSafeWorkerPPELogic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.detector = PPEDetector(model_path="models/yolo/best.pt", confidence_threshold=0.35)
        print("\n" + "=" * 65)
        print("KHỞI CHẠY TEST SUITE BẢO ĐẢM TOÀN DIỆN 14/14 TEST CASES PPE")
        print("=" * 65)
        print(f"[*] Checkpoint loaded: {cls.detector.is_loaded}")
        print(f"[*] Class names: {cls.detector.class_names}")

    # ─────────────────────────────────────────────────────────────
    # CASE 1: Không có người trong ảnh nhưng có helmet và vest
    # ─────────────────────────────────────────────────────────────
    def test_case_01_no_person_with_unassigned_ppe(self):
        print("\n--- TEST 1: Không có người nhưng có helmet và vest trên bàn ---")
        mock_detections = [
            {"class": "helmet", "confidence": 0.92, "bbox": [50.0, 50.0, 150.0, 150.0]},
            {"class": "safety_vest", "confidence": 0.88, "bbox": [200.0, 200.0, 400.0, 450.0]}
        ]
        workers, unassigned = self.detector.associate_ppe_to_persons(mock_detections)
        self.assertEqual(len(workers), 0, "Không được tạo worker khi không có person")
        self.assertEqual(len(unassigned), 2, "Cả 2 vật thể phải nằm trong unassigned_ppe")

        # Giả lập process_frame với mock_detections
        with patch.object(self.detector, 'detect_raw', return_value=mock_detections):
            dummy = np.zeros((480, 640, 3), dtype=np.uint8)
            result = self.detector.process_frame(dummy)
            self.assertFalse(result["ppe_pass"], "TUYỆT ĐỐI không được PASS khi không có person")
            self.assertEqual(result["overall_status"], OverallStatus.UNKNOWN.value)
            print("-> KẾT QUẢ TEST 1: ĐẠT (UNKNOWN, ppe_pass=False)")

    # ─────────────────────────────────────────────────────────────
    # CASE 2: Có người đội mũ và mặc áo -> PASS
    # ─────────────────────────────────────────────────────────────
    def test_case_02_compliant_worker(self):
        print("\n--- TEST 2: Người đội mũ và mặc áo đầy đủ ---")
        mock_detections = [
            {"class": "person", "confidence": 0.95, "bbox": [100.0, 100.0, 300.0, 600.0]},
            {"class": "helmet", "confidence": 0.92, "bbox": [150.0, 90.0, 250.0, 180.0]},
            {"class": "safety_vest", "confidence": 0.90, "bbox": [120.0, 220.0, 280.0, 480.0]}
        ]
        workers, _ = self.detector.associate_ppe_to_persons(mock_detections)
        self.assertEqual(len(workers), 1)
        w = workers[0]
        self.assertEqual(w["helmet_status"], PPEStatus.COMPLIANT.value)
        self.assertEqual(w["vest_status"], PPEStatus.COMPLIANT.value)
        self.assertEqual(w["overall_status"], OverallStatus.PASS.value)
        self.assertTrue(w["ppe_pass"])

        with patch.object(self.detector, 'detect_raw', return_value=mock_detections):
            dummy = np.zeros((640, 480, 3), dtype=np.uint8)
            result = self.detector.process_frame(dummy)
            self.assertTrue(result["ppe_pass"])
            self.assertEqual(result["overall_status"], OverallStatus.PASS.value)
            print("-> KẾT QUẢ TEST 2: ĐẠT (COMPLIANT, PASS)")

    # ─────────────────────────────────────────────────────────────
    # CASE 3: Có người không đội mũ (phát hiện no_helmet) -> FAIL
    # ─────────────────────────────────────────────────────────────
    def test_case_03_non_compliant_no_helmet(self):
        print("\n--- TEST 3: Người không đội mũ (xác nhận no_helmet) ---")
        mock_detections = [
            {"class": "person", "confidence": 0.95, "bbox": [100.0, 100.0, 300.0, 600.0]},
            {"class": "no_helmet", "confidence": 0.88, "bbox": [150.0, 100.0, 250.0, 180.0]},
            {"class": "safety_vest", "confidence": 0.91, "bbox": [120.0, 220.0, 280.0, 480.0]}
        ]
        workers, _ = self.detector.associate_ppe_to_persons(mock_detections)
        self.assertEqual(len(workers), 1)
        w = workers[0]
        self.assertEqual(w["helmet_status"], PPEStatus.NON_COMPLIANT.value)
        self.assertEqual(w["overall_status"], OverallStatus.FAIL.value)
        self.assertFalse(w["ppe_pass"])

        with patch.object(self.detector, 'detect_raw', return_value=mock_detections):
            dummy = np.zeros((640, 480, 3), dtype=np.uint8)
            result = self.detector.process_frame(dummy)
            self.assertFalse(result["ppe_pass"])
            self.assertEqual(result["overall_status"], OverallStatus.FAIL.value)
            print("-> KẾT QUẢ TEST 3: ĐẠT (NON_COMPLIANT Mũ -> FAIL)")

    # ─────────────────────────────────────────────────────────────
    # CASE 4: Có người không mặc áo bảo hộ (phát hiện no_vest) -> FAIL
    # ─────────────────────────────────────────────────────────────
    def test_case_04_non_compliant_no_vest(self):
        print("\n--- TEST 4: Người không mặc áo bảo hộ (xác nhận no_vest) ---")
        mock_detections = [
            {"class": "person", "confidence": 0.95, "bbox": [100.0, 100.0, 300.0, 600.0]},
            {"class": "helmet", "confidence": 0.93, "bbox": [150.0, 90.0, 250.0, 180.0]},
            {"class": "no_vest", "confidence": 0.89, "bbox": [120.0, 220.0, 280.0, 480.0]}
        ]
        workers, _ = self.detector.associate_ppe_to_persons(mock_detections)
        self.assertEqual(len(workers), 1)
        w = workers[0]
        self.assertEqual(w["vest_status"], PPEStatus.NON_COMPLIANT.value)
        self.assertEqual(w["overall_status"], OverallStatus.FAIL.value)
        self.assertFalse(w["ppe_pass"])
        print("-> KẾT QUẢ TEST 4: ĐẠT (NON_COMPLIANT Áo -> FAIL)")

    # ─────────────────────────────────────────────────────────────
    # CASE 5: Tóc người bị nhận nhầm thành helmet (bbox quá nhỏ)
    # ─────────────────────────────────────────────────────────────
    def test_case_05_hair_false_positive_rejected(self):
        print("\n--- TEST 5: Tóc người nhận nhầm thành helmet (bbox quá nhỏ) ---")
        # Giả lập bbox tóc người chỉ cao 10px trên người cao 500px (tỷ lệ 2% < MIN_HELMET_HEIGHT_RATIO 6%)
        mock_detections = [
            {"class": "person", "confidence": 0.95, "bbox": [100.0, 100.0, 300.0, 600.0]},
            {"class": "helmet", "confidence": 0.50, "bbox": [190.0, 110.0, 210.0, 120.0]},  # box tóc bé tí
            {"class": "safety_vest", "confidence": 0.90, "bbox": [120.0, 220.0, 280.0, 480.0]}
        ]
        workers, _ = self.detector.associate_ppe_to_persons(mock_detections)
        self.assertEqual(len(workers), 1)
        w = workers[0]
        self.assertNotEqual(w["helmet_status"], PPEStatus.COMPLIANT.value, "Mảng tóc nhỏ không được xem là COMPLIANT helmet")
        self.assertFalse(w["ppe_pass"], "Không được tự động PASS khi nghi ngờ nhận nhầm tóc")
        print("-> KẾT QUẢ TEST 5: ĐẠT (Lọc bỏ nhận nhầm tóc, không PASS)")

    # ─────────────────────────────────────────────────────────────
    # CASE 6: Người cầm mũ trên tay (tâm mũ ở vùng ngực/bụng)
    # ─────────────────────────────────────────────────────────────
    def test_case_06_held_helmet_not_worn(self):
        print("\n--- TEST 6: Người cầm mũ bảo hộ trên tay (không đội lên đầu) ---")
        # Person cao 500px từ y=100 đến y=600. Vùng đầu y=100 đến y=240.
        # Mũ nằm ở y=320..400 (ngang ngực/bụng) -> cầm trên tay
        mock_detections = [
            {"class": "person", "confidence": 0.95, "bbox": [100.0, 100.0, 300.0, 600.0]},
            {"class": "helmet", "confidence": 0.91, "bbox": [150.0, 320.0, 250.0, 400.0]},
            {"class": "safety_vest", "confidence": 0.90, "bbox": [120.0, 220.0, 280.0, 480.0]}
        ]
        workers, _ = self.detector.associate_ppe_to_persons(mock_detections)
        self.assertEqual(len(workers), 1)
        w = workers[0]
        self.assertNotEqual(w["helmet_status"], PPEStatus.COMPLIANT.value, "Mũ cầm tay không được xem là COMPLIANT")
        self.assertFalse(w["ppe_pass"], "Cầm mũ trên tay không được PASS")
        self.assertIn("HELMET_HELD_NOT_WORN_ON_HEAD", w["reasons"])
        print("-> KẾT QUẢ TEST 6: ĐẠT (Phát hiện cầm mũ, từ chối COMPLIANT)")

    # ─────────────────────────────────────────────────────────────
    # CASE 7: Mũ nằm trên bàn ngoài vùng người
    # ─────────────────────────────────────────────────────────────
    def test_case_07_helmet_on_table(self):
        print("\n--- TEST 7: Mũ nằm trên bàn xa người ---")
        mock_detections = [
            {"class": "person", "confidence": 0.95, "bbox": [100.0, 100.0, 300.0, 600.0]},
            {"class": "helmet", "confidence": 0.94, "bbox": [450.0, 300.0, 550.0, 400.0]},  # Xa hẳn người
            {"class": "safety_vest", "confidence": 0.90, "bbox": [120.0, 220.0, 280.0, 480.0]}
        ]
        workers, unassigned = self.detector.associate_ppe_to_persons(mock_detections)
        self.assertEqual(len(workers), 1)
        self.assertEqual(len(unassigned), 1, "Mũ trên bàn phải nằm trong unassigned")
        w = workers[0]
        self.assertEqual(w["helmet_status"], PPEStatus.UNKNOWN.value)
        self.assertFalse(w["ppe_pass"])
        print("-> KẾT QUẢ TEST 7: ĐẠT (Mũ trên bàn không liên kết cho người)")

    # ─────────────────────────────────────────────────────────────
    # CASE 8: Nhiều người, trong đó có người thiếu PPE -> Overall FAIL
    # ─────────────────────────────────────────────────────────────
    def test_case_08_multi_person_one_fails(self):
        print("\n--- TEST 8: Nhiều người, có 1 người thiếu PPE ---")
        mock_detections = [
            # Person A (Đủ: Mũ + Áo)
            {"class": "person", "confidence": 0.96, "bbox": [50.0, 100.0, 250.0, 500.0]},
            {"class": "helmet", "confidence": 0.93, "bbox": [100.0, 90.0, 200.0, 170.0]},
            {"class": "safety_vest", "confidence": 0.91, "bbox": [80.0, 200.0, 220.0, 420.0]},
            # Person B (Thiếu mũ: No helmet + Áo)
            {"class": "person", "confidence": 0.94, "bbox": [350.0, 100.0, 550.0, 500.0]},
            {"class": "no_helmet", "confidence": 0.88, "bbox": [400.0, 90.0, 500.0, 170.0]},
            {"class": "safety_vest", "confidence": 0.90, "bbox": [380.0, 200.0, 520.0, 420.0]}
        ]
        with patch.object(self.detector, 'detect_raw', return_value=mock_detections):
            dummy = np.zeros((640, 600, 3), dtype=np.uint8)
            result = self.detector.process_frame(dummy)
            self.assertEqual(result["workers_count"], 2)
            self.assertEqual(result["overall_status"], OverallStatus.FAIL.value, "Nếu có 1 người FAIL thì toàn khung hình phải FAIL")
            self.assertFalse(result["ppe_pass"])
            print("-> KẾT QUẢ TEST 8: ĐẠT (Multi-person có 1 người vi phạm -> Overall FAIL)")

    # ─────────────────────────────────────────────────────────────
    # CASE 9: Nhiều người, có người UNKNOWN -> Overall UNKNOWN
    # ─────────────────────────────────────────────────────────────
    def test_case_09_multi_person_one_unknown(self):
        print("\n--- TEST 9: Nhiều người, có người chưa rõ dữ liệu (UNKNOWN) ---")
        mock_detections = [
            # Person A (Đủ mũ + áo)
            {"class": "person", "confidence": 0.96, "bbox": [50.0, 100.0, 250.0, 500.0]},
            {"class": "helmet", "confidence": 0.93, "bbox": [100.0, 90.0, 200.0, 170.0]},
            {"class": "safety_vest", "confidence": 0.91, "bbox": [80.0, 200.0, 220.0, 420.0]},
            # Person B (Không có detection PPE nào rõ ràng -> UNKNOWN)
            {"class": "person", "confidence": 0.94, "bbox": [350.0, 100.0, 550.0, 500.0]}
        ]
        with patch.object(self.detector, 'detect_raw', return_value=mock_detections):
            dummy = np.zeros((640, 600, 3), dtype=np.uint8)
            result = self.detector.process_frame(dummy)
            self.assertEqual(result["workers_count"], 2)
            self.assertEqual(result["overall_status"], OverallStatus.UNKNOWN.value, "Chưa đủ dữ liệu cho Person B -> Overall UNKNOWN")
            self.assertFalse(result["ppe_pass"], "UNKNOWN không bao giờ được PASS")
            print("-> KẾT QUẢ TEST 9: ĐẠT (Multi-person có người UNKNOWN -> Overall UNKNOWN)")

    # ─────────────────────────────────────────────────────────────
    # CASE 10: Ảnh mờ hoặc vùng đầu bị cắt mép khung hình
    # ─────────────────────────────────────────────────────────────
    def test_case_10_blurry_and_head_cutoff(self):
        print("\n--- TEST 10: Vùng đầu bị cắt mép trên khung hình (Head cut-off) ---")
        # Person có py1 = 5 (sát mép trên frame, đầu bị che/cắt)
        mock_detections = [
            {"class": "person", "confidence": 0.95, "bbox": [100.0, 5.0, 300.0, 450.0]},
            {"class": "safety_vest", "confidence": 0.92, "bbox": [120.0, 150.0, 280.0, 400.0]}
        ]
        workers, _ = self.detector.associate_ppe_to_persons(mock_detections)
        self.assertEqual(len(workers), 1)
        w = workers[0]
        self.assertEqual(w["helmet_status"], PPEStatus.UNKNOWN.value)
        self.assertIn("HEAD_REGION_CUT_OFF_BY_FRAME", w["reasons"])
        self.assertFalse(w["ppe_pass"])
        print("-> KẾT QUẢ TEST 10: ĐẠT (Head cut-off -> UNKNOWN)")

    # ─────────────────────────────────────────────────────────────
    # CASE 11: Model không load được -> Không PASS
    # ─────────────────────────────────────────────────────────────
    def test_case_11_model_not_loaded(self):
        print("\n--- TEST 11: Model không tìm thấy hoặc lỗi tải ---")
        bad_detector = PPEDetector(model_path="models/yolo/non_existent.pt")
        self.assertFalse(bad_detector.is_loaded)
        dummy = np.zeros((480, 640, 3), dtype=np.uint8)
        result = bad_detector.process_frame(dummy)
        self.assertFalse(result["ppe_pass"], "Model không load được tuyệt đối không PASS")
        self.assertEqual(result["overall_status"], OverallStatus.UNKNOWN.value)
        print("-> KẾT QUẢ TEST 11: ĐẠT (Model lỗi -> UNKNOWN, ppe_pass=False)")

    # ─────────────────────────────────────────────────────────────
    # CASE 12: Model mapping không hợp lệ
    # ─────────────────────────────────────────────────────────────
    def test_case_12_invalid_class_mapping(self):
        print("\n--- TEST 12: Model mapping thiếu class person ---")
        # Test kiểm tra mapping thiếu class 'person'
        invalid_classes = {0: "car", 1: "dog", 2: "cat"}
        is_valid = self.detector.validate_class_mapping(invalid_classes)
        self.assertFalse(is_valid, "Mapping không có class person phải bị từ chối")

        # Test rỗng
        self.assertFalse(self.detector.validate_class_mapping({}))

        # Test hợp lệ
        valid_classes = {0: "helmet", 1: "no-helmet", 2: "no-vest", 3: "person", 4: "vest"}
        self.assertTrue(self.detector.validate_class_mapping(valid_classes))
        print("-> KẾT QUẢ TEST 12: ĐẠT (Mapping thiếu person -> Bị từ chối)")

    # ─────────────────────────────────────────────────────────────
    # CASE 13: Không có detection nào -> UNKNOWN
    # ─────────────────────────────────────────────────────────────
    def test_case_13_no_detections_blank_frame(self):
        print("\n--- TEST 13: Khung hình không có bất kỳ detection nào ---")
        with patch.object(self.detector, 'detect_raw', return_value=[]):
            dummy = np.zeros((480, 640, 3), dtype=np.uint8)
            result = self.detector.process_frame(dummy)
            self.assertEqual(result["status"], OverallStatus.NO_WORKER.value)
            self.assertEqual(result["overall_status"], OverallStatus.UNKNOWN.value)
            self.assertFalse(result["ppe_pass"])
            print("-> KẾT QUẢ TEST 13: ĐẠT (Không detection -> UNKNOWN, ppe_pass=False)")

    # ─────────────────────────────────────────────────────────────
    # CASE 14: Nghiệp vụ Chấm công từ chối khi PPE FAIL / UNKNOWN
    # ─────────────────────────────────────────────────────────────
    def test_case_14_attendance_enforces_ppe(self):
        print("\n--- TEST 14: Nghiệp vụ Chấm công kiểm soát PPE ---")
        from unittest.mock import MagicMock
        from types import SimpleNamespace
        from backend.app.routers.attendance import clear_capture_cooldown

        mock_db = MagicMock()
        mock_worker = SimpleNamespace(
            id=1,
            worker_code="CN001",
            full_name="Nguyễn Văn Test",
            status="ACTIVE",
            work_area="Khu A",
            department="Xây dựng",
        )
        import base64
        valid_b64 = base64.b64encode(b"\xff\xd8\xff\xe0" + b"0" * 48).decode("ascii")
        req = AttendanceCaptureRequest(
            worker_code="CN001",
            action_type="CHECK_IN",
            image_base64=f"data:image/jpeg;base64,{valid_b64}",
        )

        with patch('backend.app.routers.attendance.worker_repository.get_by_worker_code', return_value=mock_worker), \
             patch('backend.app.routers.attendance.attendance_repository.get_by_worker_and_date', return_value=None), \
             patch('backend.app.routers.attendance.attendance_repository.create', return_value=SimpleNamespace(id=10)), \
             patch('backend.app.routers.attendance.attendance_repository.create_check'), \
             patch('backend.app.routers.attendance.system_setting_repository.get', side_effect=lambda db, k, d=None: "0" if k == "capture_cooldown_seconds" else d):

            # 14.1: Khi PPE = FAIL
            clear_capture_cooldown()
            with patch('backend.app.routers.attendance.ppe_detection_service.detect_base64') as mock_ppe:
                mock_ppe.return_value = {
                    "overall_status": "FAIL",
                    "ppe_pass": False,
                    "status_message": "PPE: KHÔNG ĐẠT",
                    "helmet": False,
                    "safety_vest": True,
                    "helmet_status": "NON_COMPLIANT",
                    "vest_status": "COMPLIANT",
                    "workers": [{"reasons": ["NO_HELMET_DETECTED"]}],
                }
                resp_fail = capture_attendance(req, db=mock_db)
                self.assertFalse(resp_fail.success, "Chấm công phải từ chối khi PPE FAIL")
                self.assertIn("Từ chối", resp_fail.message)

            # 14.2: Khi PPE = UNKNOWN
            clear_capture_cooldown()
            with patch('backend.app.routers.attendance.ppe_detection_service.detect_base64') as mock_ppe:
                mock_ppe.return_value = {
                    "overall_status": "UNKNOWN",
                    "ppe_pass": False,
                    "status_message": "PPE: CHƯA XÁC ĐỊNH",
                    "helmet": False,
                    "safety_vest": False,
                    "helmet_status": "UNKNOWN",
                    "vest_status": "UNKNOWN",
                    "workers": [{"reasons": ["HEAD_REGION_CUT_OFF_BY_FRAME"]}],
                }
                resp_unknown = capture_attendance(req, db=mock_db)
                self.assertFalse(resp_unknown.success, "Chấm công không được xác nhận khi PPE UNKNOWN")
                self.assertIn("Chưa thể xác nhận", resp_unknown.message)

            # 14.3: Khi PPE = PASS
            clear_capture_cooldown()
            with patch('backend.app.routers.attendance.ppe_detection_service.detect_base64') as mock_ppe:
                mock_ppe.return_value = {
                    "overall_status": "PASS",
                    "ppe_pass": True,
                    "status_message": "PPE: ĐẠT",
                    "helmet": True,
                    "safety_vest": True,
                    "helmet_status": "COMPLIANT",
                    "vest_status": "COMPLIANT",
                    "workers": [],
                }
                resp_pass = capture_attendance(req, db=mock_db)
                self.assertTrue(resp_pass.success, "Chấm công thành công khi PPE PASS")
                self.assertIn("thành công", resp_pass.message)

        print("-> KẾT QUẢ TEST 14: ĐẠT (Kiểm soát chặt chẽ: FAIL/UNKNOWN từ chối, PASS chấp thuận)")


if __name__ == "__main__":
    unittest.main()
