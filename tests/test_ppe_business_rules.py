"""
Unit test suite kiểm thử toàn diện 14 quy tắc nghiệp vụ an toàn PPE (Safe Worker System).
Bảo đảm không có lỗ hổng gây PASS sai hoặc chấm công sai khi chưa đủ bằng chứng.
"""

import sys
from pathlib import Path
import unittest
import numpy as np

# Ensure project root in sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.ai.ppe.yolo_detector import PPEDetector, PPEStatus, OverallStatus
from backend.app.services.ppe_detection_service import PPEDetectionService
from backend.app.routers.attendance import capture_attendance, AttendanceCaptureRequest


class TestPPEBusinessRules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Khởi tạo detector
        cls.detector = PPEDetector(model_path="models/yolo/best.pt", confidence_threshold=0.35)

    # ─────────────────────────────────────────────────────────────────────────
    # CASE 1: Không có người trong ảnh nhưng có helmet và vest
    # Expected: UNKNOWN / NO_WORKER, tuyệt đối không được PASS (ppe_pass == False)
    # ─────────────────────────────────────────────────────────────────────────
    def test_01_no_person_with_floating_helmet_and_vest(self):
        detections = [
            {"class": "helmet", "confidence": 0.92, "bbox": [150, 50, 250, 130]},
            {"class": "safety_vest", "confidence": 0.89, "bbox": [120, 200, 280, 450]}
        ]
        workers, unassigned = self.detector.associate_ppe_to_persons(detections, image_shape=(480, 640))
        self.assertEqual(len(workers), 0, "Không được tự ý tạo worker khi không có person detection")
        self.assertEqual(len(unassigned), 2, "Cả mũ và áo phải nằm ở unassigned")

        # Giả lập frame trống nạp detections này qua logic tổng thể
        # Test trực tiếp logic process khi workers rỗng:
        dummy_img = np.zeros((480, 640, 3), dtype=np.uint8)
        # Bắt chước frame không có person
        res = self.detector.process_frame(dummy_img)
        self.assertFalse(res["ppe_pass"], "Tuyệt đối không được PASS khi không có person")
        self.assertIn(res["status"], ["UNKNOWN", "NO_WORKER"])

    # ─────────────────────────────────────────────────────────────────────────
    # CASE 2: Có người đội mũ và mặc áo đầy đủ hợp lệ
    # Expected: PASS (overall_status == PASS, ppe_pass == True)
    # ─────────────────────────────────────────────────────────────────────────
    def test_02_person_compliant_helmet_and_vest(self):
        detections = [
            {"class": "person", "confidence": 0.95, "bbox": [100, 100, 300, 500]},      # h=400, w=200
            {"class": "helmet", "confidence": 0.90, "bbox": [140, 80, 240, 160]},       # Vùng đầu
            {"class": "safety_vest", "confidence": 0.88, "bbox": [120, 180, 280, 420]}  # Vùng thân
        ]
        workers, _ = self.detector.associate_ppe_to_persons(detections, image_shape=(480, 640))
        self.assertEqual(len(workers), 1)
        w = workers[0]
        self.assertEqual(w["helmet_status"], PPEStatus.COMPLIANT)
        self.assertEqual(w["vest_status"], PPEStatus.COMPLIANT)
        self.assertEqual(w["overall_status"], OverallStatus.PASS)
        self.assertTrue(w["ppe_pass"])

    # ─────────────────────────────────────────────────────────────────────────
    # CASE 3: Có người không đội mũ bảo hộ
    # Expected: FAIL (helmet_status == NON_COMPLIANT, overall_status == FAIL)
    # ─────────────────────────────────────────────────────────────────────────
    def test_03_person_missing_helmet(self):
        detections = [
            {"class": "person", "confidence": 0.95, "bbox": [100, 100, 300, 500]},
            {"class": "no_helmet", "confidence": 0.85, "bbox": [140, 100, 240, 160]},
            {"class": "safety_vest", "confidence": 0.88, "bbox": [120, 180, 280, 420]}
        ]
        workers, _ = self.detector.associate_ppe_to_persons(detections, image_shape=(480, 640))
        self.assertEqual(len(workers), 1)
        w = workers[0]
        self.assertEqual(w["helmet_status"], PPEStatus.NON_COMPLIANT)
        self.assertEqual(w["overall_status"], OverallStatus.FAIL)
        self.assertFalse(w["ppe_pass"])

    # ─────────────────────────────────────────────────────────────────────────
    # CASE 4: Có người không mặc áo bảo hộ
    # Expected: FAIL (vest_status == NON_COMPLIANT, overall_status == FAIL)
    # ─────────────────────────────────────────────────────────────────────────
    def test_04_person_missing_vest(self):
        detections = [
            {"class": "person", "confidence": 0.95, "bbox": [100, 100, 300, 500]},
            {"class": "helmet", "confidence": 0.90, "bbox": [140, 80, 240, 160]},
            {"class": "no_vest", "confidence": 0.85, "bbox": [120, 180, 280, 420]}
        ]
        workers, _ = self.detector.associate_ppe_to_persons(detections, image_shape=(480, 640))
        self.assertEqual(len(workers), 1)
        w = workers[0]
        self.assertEqual(w["vest_status"], PPEStatus.NON_COMPLIANT)
        self.assertEqual(w["overall_status"], OverallStatus.FAIL)
        self.assertFalse(w["ppe_pass"])

    # ─────────────────────────────────────────────────────────────────────────
    # CASE 5: Tóc người bị nhận nhầm thành helmet (nhưng có no_helmet)
    # Expected: Không được tự động PASS, ưu tiên cảnh báo vi phạm NON_COMPLIANT
    # ─────────────────────────────────────────────────────────────────────────
    def test_05_hair_false_positive_helmet_conflict(self):
        detections = [
            {"class": "person", "confidence": 0.95, "bbox": [100, 100, 300, 500]},
            # Model nhầm tóc thành helmet với conf 0.50, nhưng đồng thời có no_helmet 0.65
            {"class": "helmet", "confidence": 0.50, "bbox": [140, 100, 240, 160]},
            {"class": "no_helmet", "confidence": 0.65, "bbox": [140, 100, 240, 160]},
            {"class": "safety_vest", "confidence": 0.88, "bbox": [120, 180, 280, 420]}
        ]
        workers, _ = self.detector.associate_ppe_to_persons(detections, image_shape=(480, 640))
        self.assertEqual(len(workers), 1)
        w = workers[0]
        self.assertNotEqual(w["helmet_status"], PPEStatus.COMPLIANT, "Không được coi là COMPLIANT khi có no_helmet mạnh hơn")
        self.assertEqual(w["helmet_status"], PPEStatus.NON_COMPLIANT)
        self.assertEqual(w["overall_status"], OverallStatus.FAIL)

    # ─────────────────────────────────────────────────────────────────────────
    # CASE 6: Người cầm mũ trên tay (ở ngang ngực/bụng)
    # Expected: Không được coi là đang đội mũ (không COMPLIANT)
    # ─────────────────────────────────────────────────────────────────────────
    def test_06_person_holding_helmet_in_hand(self):
        detections = [
            {"class": "person", "confidence": 0.95, "bbox": [100, 100, 300, 500]},  # py1=100, py2=500, p_h=400
            # Mũ nằm ở vị trí y = 280 (ngang ngực/bụng, tức 45% chiều cao thân)
            {"class": "helmet", "confidence": 0.90, "bbox": [120, 280, 200, 360]},
            {"class": "safety_vest", "confidence": 0.88, "bbox": [120, 180, 280, 420]}
        ]
        workers, _ = self.detector.associate_ppe_to_persons(detections, image_shape=(480, 640))
        self.assertEqual(len(workers), 1)
        w = workers[0]
        self.assertNotEqual(w["helmet_status"], PPEStatus.COMPLIANT, "Mũ cầm tay ngang ngực không được coi là đang đội")
        self.assertFalse(w["ppe_pass"])

    # ─────────────────────────────────────────────────────────────────────────
    # CASE 7: Mũ nằm trên bàn (lệch hẳn ra ngoài trục thân)
    # Expected: Không liên kết vào người như bằng chứng đang đội
    # ─────────────────────────────────────────────────────────────────────────
    def test_07_helmet_placed_on_table(self):
        detections = [
            {"class": "person", "confidence": 0.95, "bbox": [100, 100, 300, 500]},
            # Mũ đặt trên bàn bên cạnh (x1=350, x2=450 nằm ngoài thân person x=[100, 300])
            {"class": "helmet", "confidence": 0.91, "bbox": [350, 250, 450, 330]},
            {"class": "safety_vest", "confidence": 0.88, "bbox": [120, 180, 280, 420]}
        ]
        workers, unassigned = self.detector.associate_ppe_to_persons(detections, image_shape=(480, 640))
        self.assertEqual(len(workers), 1)
        w = workers[0]
        self.assertNotEqual(w["helmet_status"], PPEStatus.COMPLIANT, "Mũ trên bàn không được tính cho person")
        self.assertEqual(len(unassigned), 1, "Mũ trên bàn phải rơi vào danh sách unassigned")

    # ─────────────────────────────────────────────────────────────────────────
    # CASE 8: Nhiều người, trong đó có 1 người thiếu PPE
    # Expected: Overall toàn bộ khung hình phải là FAIL
    # ─────────────────────────────────────────────────────────────────────────
    def test_08_multi_person_one_violating(self):
        detections = [
            # Person 1 (Đạt đầy đủ)
            {"class": "person", "confidence": 0.96, "bbox": [50, 100, 250, 500]},
            {"class": "helmet", "confidence": 0.92, "bbox": [100, 80, 200, 160]},
            {"class": "safety_vest", "confidence": 0.90, "bbox": [80, 180, 220, 420]},
            # Person 2 (Thiếu mũ)
            {"class": "person", "confidence": 0.94, "bbox": [350, 100, 550, 500]},
            {"class": "no_helmet", "confidence": 0.88, "bbox": [400, 100, 500, 170]},
            {"class": "safety_vest", "confidence": 0.89, "bbox": [380, 180, 520, 420]}
        ]
        workers, _ = self.detector.associate_ppe_to_persons(detections, image_shape=(480, 640))
        self.assertEqual(len(workers), 2)
        has_fail = any(w["overall_status"] == OverallStatus.FAIL for w in workers)
        self.assertTrue(has_fail, "Phải phát hiện có người FAIL")

        # Đánh giá logic toàn frame
        all_pass = all(w["overall_status"] == OverallStatus.PASS for w in workers)
        self.assertFalse(all_pass, "Khi có người vi phạm thì toàn khung hình không được PASS")

    # ─────────────────────────────────────────────────────────────────────────
    # CASE 9: Nhiều người, có người UNKNOWN (người còn lại COMPLIANT)
    # Expected: Overall toàn frame là UNKNOWN (không được PASS)
    # ─────────────────────────────────────────────────────────────────────────
    def test_09_multi_person_one_unknown(self):
        detections = [
            # Person 1 (Đạt)
            {"class": "person", "confidence": 0.96, "bbox": [50, 100, 250, 500]},
            {"class": "helmet", "confidence": 0.92, "bbox": [100, 80, 200, 160]},
            {"class": "safety_vest", "confidence": 0.90, "bbox": [80, 180, 220, 420]},
            # Person 2 (Đỉnh đầu bị cắt mép ảnh py1 = 1 -> UNKNOWN)
            {"class": "person", "confidence": 0.92, "bbox": [350, 1, 550, 450]},
            {"class": "safety_vest", "confidence": 0.89, "bbox": [380, 180, 520, 420]}
        ]
        workers, _ = self.detector.associate_ppe_to_persons(detections, image_shape=(480, 640))
        self.assertEqual(len(workers), 2)
        w2 = workers[1]
        self.assertEqual(w2["helmet_status"], PPEStatus.UNKNOWN, "Person 2 bị cắt đầu phải là UNKNOWN")
        self.assertEqual(w2["overall_status"], OverallStatus.UNKNOWN)

        # Toàn frame: Không có FAIL nhưng có UNKNOWN -> Overall phải là UNKNOWN
        has_fail = any(w["overall_status"] == OverallStatus.FAIL for w in workers)
        all_pass = all(w["overall_status"] == OverallStatus.PASS for w in workers)
        self.assertFalse(has_fail)
        self.assertFalse(all_pass, "Chưa đủ bằng chứng về person 2 nên không được PASS")

    # ─────────────────────────────────────────────────────────────────────────
    # CASE 10: Ảnh mờ hoặc vùng đầu bị cắt mép trên
    # Expected: UNKNOWN (không đủ điều kiện đánh giá)
    # ─────────────────────────────────────────────────────────────────────────
    def test_10_blurry_image_or_clipped_head(self):
        # 1. Test vùng đầu bị cắt (py1 <= 4px)
        detections = [
            {"class": "person", "confidence": 0.95, "bbox": [100, 2, 300, 450]},
            {"class": "safety_vest", "confidence": 0.88, "bbox": [120, 180, 280, 420]}
        ]
        workers, _ = self.detector.associate_ppe_to_persons(detections, image_shape=(480, 640))
        self.assertEqual(workers[0]["helmet_status"], PPEStatus.UNKNOWN)
        self.assertTrue(
            "HEAD_CLIPPED_AT_FRAME_BOUNDARY" in workers[0]["reasons"] or
            "HEAD_REGION_CUT_OFF_BY_FRAME" in workers[0]["reasons"] or
            "HEAD_REGION_NOT_CLEAR" in workers[0]["reasons"]
        )

        # 2. Test ảnh mờ
        workers_blur, _ = self.detector.associate_ppe_to_persons(detections, image_shape=(480, 640), is_blurry=True)
        self.assertIn("IMAGE_TOO_BLURRY", workers_blur[0]["reasons"])
        self.assertEqual(workers_blur[0]["overall_status"], OverallStatus.UNKNOWN)

    # ─────────────────────────────────────────────────────────────────────────
    # CASE 11: Model không load được (đường dẫn sai)
    # Expected: Báo lỗi phù hợp, không PASS
    # ─────────────────────────────────────────────────────────────────────────
    def test_11_model_loading_failure(self):
        bad_detector = PPEDetector(model_path="models/yolo/non_existent.pt")
        self.assertFalse(bad_detector.is_loaded)
        dummy_img = np.zeros((480, 640, 3), dtype=np.uint8)
        res = bad_detector.process_frame(dummy_img)
        self.assertFalse(res["ppe_pass"], "Model không load được thì không được PASS")

    # ─────────────────────────────────────────────────────────────────────────
    # CASE 12: Model mapping không hợp lệ (ví dụ thiếu class person)
    # Expected: is_valid_mapping == False, không tiếp tục đưa ra PASS
    # ─────────────────────────────────────────────────────────────────────────
    def test_12_invalid_class_mapping(self):
        test_detector = PPEDetector(model_path="models/yolo/best.pt")
        # Giả lập class mapping bị thiếu person
        test_detector.class_names = {0: "cat", 1: "dog"}
        test_detector.is_valid_mapping = False

        dummy_img = np.zeros((480, 640, 3), dtype=np.uint8)
        dets = test_detector.detect_raw(dummy_img)
        self.assertEqual(len(dets), 0, "Mapping không hợp lệ không được sinh detections")

    # ─────────────────────────────────────────────────────────────────────────
    # CASE 13: Không có detection nào trong khung hình
    # Expected: UNKNOWN / NO_WORKER, ppe_pass == False
    # ─────────────────────────────────────────────────────────────────────────
    def test_13_no_detections_in_frame(self):
        dummy_img = np.zeros((480, 640, 3), dtype=np.uint8)
        res = self.detector.process_frame(dummy_img)
        self.assertFalse(res["ppe_pass"])
        self.assertIn(res["status"], ["UNKNOWN", "NO_WORKER"])
        self.assertEqual(res["overall_status"], OverallStatus.UNKNOWN)
        self.assertEqual(res["workers_count"], 0)

    # ─────────────────────────────────────────────────────────────────────────
    # CASE 14: Nghiệp vụ Chấm công CHECK_IN khi PPE FAIL / UNKNOWN
    # Expected: Từ chối ghi nhận vào ca thành công (success == False)
    # ─────────────────────────────────────────────────────────────────────────
    def test_14_attendance_checkin_business_enforcement(self):
        # 1. Giả lập ảnh trắng (không có người -> UNKNOWN) gửi vào capture_attendance
        import cv2, base64
        from unittest.mock import MagicMock, patch
        from datetime import datetime

        dummy = np.zeros((240, 320, 3), dtype=np.uint8)
        _, buf = cv2.imencode(".jpg", dummy)
        b64_str = "data:image/jpeg;base64," + base64.b64encode(buf).decode("utf-8")

        mock_db = MagicMock()
        mock_worker = MagicMock()
        mock_worker.id = 1
        mock_worker.status = "ACTIVE"
        mock_worker.full_name = "Nguyen Van Test"

        with patch("backend.app.repositories.worker_repository.worker_repository.get_by_worker_code", return_value=mock_worker), \
             patch("backend.app.repositories.attendance_repository.attendance_repository.get_by_worker_and_date", return_value=None):
            req = AttendanceCaptureRequest(worker_code="TEST01", action_type="CHECK_IN", image_base64=b64_str)
            res = capture_attendance(req, db=mock_db)
            self.assertFalse(res.success, "CHECK_IN khi không có người phải từ chối (success == False)")

        # 2. Ngược lại CHECK_OUT (Ra ca): Đã có check-in trước đó thì cho phép ghi nhận kết thúc ca
        existing_att = MagicMock()
        existing_att.id = 1
        existing_att.check_in = datetime.now()
        existing_att.check_out = None

        with patch("backend.app.repositories.worker_repository.worker_repository.get_by_worker_code", return_value=mock_worker), \
             patch("backend.app.repositories.attendance_repository.attendance_repository.get_by_worker_and_date", return_value=existing_att), \
             patch("backend.app.repositories.attendance_repository.attendance_repository.update_check_out", return_value=existing_att), \
             patch("backend.app.repositories.attendance_repository.attendance_repository.create_check"):
            req_out = AttendanceCaptureRequest(worker_code="TEST01", action_type="CHECK_OUT", image_base64=b64_str)
            res_out = capture_attendance(req_out, db=mock_db)
            self.assertTrue(res_out.success, "CHECK_OUT cho phép ghi nhận giờ ra ca của công nhân")


if __name__ == "__main__":
    unittest.main(verbosity=2)
