"""
Unit test suite for YOLO11 PPE Detection.
Tests the 7 standard test cases specified in the requirement:
1. Person + Helmet + Vest -> PPE PASS
2. Person + No Helmet + Vest -> PPE FAIL
3. Person + Helmet + No Vest -> PPE FAIL
4. Person + No Helmet + No Vest -> PPE FAIL
5. No Person -> NO WORKER DETECTED
6. Multiple Persons -> Correct spatial association per person
7. Continuous webcam / Model loaded once check
"""

import sys
from pathlib import Path
import numpy as np

# Ensure project root is in sys.path
PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.ai.ppe.yolo_detector import PPEDetector
from backend.app.services.ppe_detection_service import ppe_detection_service, PPEDetectionService


def run_ppe_tests():
    print("=" * 60)
    print("BẮT ĐẦU CHẠY BỘ TEST KIỂM THỬ YOLO11 PPE DETECTION")
    print("=" * 60)

    detector = PPEDetector(model_path="models/yolo/best.pt", confidence_threshold=0.5)
    print(f"[*] Model Loaded: {detector.is_loaded}")
    print(f"[*] Model Classes ({len(detector.class_names)}): {detector.class_names}")

    # --- TEST 1: Người + Mũ + Áo -> PPE ĐẠT ---
    print("\n--- TEST 1: Người + Mũ + Áo ---")
    mock_detections_1 = [
        {"class": "person", "confidence": 0.95, "bbox": [100, 100, 300, 600]},
        {"class": "helmet", "confidence": 0.92, "bbox": [150, 90, 250, 180]},
        {"class": "safety_vest", "confidence": 0.90, "bbox": [120, 220, 280, 480]}
    ]
    workers_1, _ = detector.associate_ppe_to_persons(mock_detections_1)
    assert len(workers_1) == 1, "Phải có đúng 1 worker"
    w1 = workers_1[0]
    print(f"Worker 1: Helmet={w1['has_helmet']}, Vest={w1['has_safety_vest']}, Pass={w1['ppe_pass']}")
    assert w1["ppe_pass"] is True, "Test 1 Thất bại: Mong đợi PPE ĐẠT"
    print("-> KẾT QUẢ TEST 1: PASS (PPE ĐẠT)")

    # --- TEST 2: Người + Không mũ + Áo -> PPE KHÔNG ĐẠT ---
    print("\n--- TEST 2: Người + Không mũ + Áo ---")
    mock_detections_2 = [
        {"class": "person", "confidence": 0.95, "bbox": [100, 100, 300, 600]},
        {"class": "no_helmet", "confidence": 0.91, "bbox": [150, 100, 250, 180]},
        {"class": "safety_vest", "confidence": 0.93, "bbox": [120, 220, 280, 480]}
    ]
    workers_2, _ = detector.associate_ppe_to_persons(mock_detections_2)
    assert len(workers_2) == 1
    w2 = workers_2[0]
    print(f"Worker 2: Helmet={w2['has_helmet']}, Vest={w2['has_safety_vest']}, Pass={w2['ppe_pass']}")
    assert w2["ppe_pass"] is False, "Test 2 Thất bại: Mong đợi PPE KHÔNG ĐẠT"
    assert w2["has_helmet"] is False
    assert w2["has_safety_vest"] is True
    print("-> KẾT QUẢ TEST 2: PASS (PPE KHÔNG ĐẠT)")

    # --- TEST 3: Người + Mũ + Không áo -> PPE KHÔNG ĐẠT ---
    print("\n--- TEST 3: Người + Mũ + Không áo ---")
    mock_detections_3 = [
        {"class": "person", "confidence": 0.95, "bbox": [100, 100, 300, 600]},
        {"class": "helmet", "confidence": 0.94, "bbox": [150, 90, 250, 180]},
        {"class": "no_vest", "confidence": 0.89, "bbox": [120, 220, 280, 480]}
    ]
    workers_3, _ = detector.associate_ppe_to_persons(mock_detections_3)
    assert len(workers_3) == 1
    w3 = workers_3[0]
    print(f"Worker 3: Helmet={w3['has_helmet']}, Vest={w3['has_safety_vest']}, Pass={w3['ppe_pass']}")
    assert w3["ppe_pass"] is False, "Test 3 Thất bại: Mong đợi PPE KHÔNG ĐẠT"
    assert w3["has_helmet"] is True
    assert w3["has_safety_vest"] is False
    print("-> KẾT QUẢ TEST 3: PASS (PPE KHÔNG ĐẠT)")

    # --- TEST 4: Người + Không mũ + Không áo -> PPE KHÔNG ĐẠT ---
    print("\n--- TEST 4: Người + Không mũ + Không áo ---")
    mock_detections_4 = [
        {"class": "person", "confidence": 0.95, "bbox": [100, 100, 300, 600]},
        {"class": "no_helmet", "confidence": 0.90, "bbox": [150, 90, 250, 180]},
        {"class": "no_vest", "confidence": 0.88, "bbox": [120, 220, 280, 480]}
    ]
    workers_4, _ = detector.associate_ppe_to_persons(mock_detections_4)
    assert len(workers_4) == 1
    w4 = workers_4[0]
    print(f"Worker 4: Helmet={w4['has_helmet']}, Vest={w4['has_safety_vest']}, Pass={w4['ppe_pass']}")
    assert w4["ppe_pass"] is False, "Test 4 Thất bại: Mong đợi PPE KHÔNG ĐẠT"
    assert w4["has_helmet"] is False
    assert w4["has_safety_vest"] is False
    print("-> KẾT QUẢ TEST 4: PASS (PPE KHÔNG ĐẠT)")

    # --- TEST 5: Không có person -> Không phát hiện công nhân ---
    print("\n--- TEST 5: Không có person ---")
    dummy_frame = np.zeros((480, 640, 3), dtype=np.uint8)
    res_5 = detector.process_frame(dummy_frame)
    print(f"Status: {res_5['status']}, Message: {res_5['status_message']}, Pass: {res_5['ppe_pass']}")
    assert res_5["status"] == "NO_WORKER", "Test 5 Thất bại: Phải trả về NO_WORKER"
    assert res_5["ppe_pass"] is False, "Test 5 Thất bại: Không có người không được ĐẠT"
    print("-> KẾT QUẢ TEST 5: PASS (Không phát hiện công nhân)")

    # --- TEST 6: Nhiều Person -> Phân chia và liên kết độc lập từng Person ---
    print("\n--- TEST 6: Nhiều Person ---")
    mock_detections_6 = [
        # Person A (Đạt: Mũ + Áo)
        {"class": "person", "confidence": 0.96, "bbox": [50, 100, 250, 500]},
        {"class": "helmet", "confidence": 0.93, "bbox": [100, 90, 200, 170]},
        {"class": "safety_vest", "confidence": 0.91, "bbox": [80, 200, 220, 420]},
        # Person B (Thiếu mũ: No helmet + Áo)
        {"class": "person", "confidence": 0.94, "bbox": [350, 100, 550, 500]},
        {"class": "no_helmet", "confidence": 0.88, "bbox": [400, 90, 500, 170]},
        {"class": "safety_vest", "confidence": 0.90, "bbox": [380, 200, 520, 420]}
    ]
    workers_6, _ = detector.associate_ppe_to_persons(mock_detections_6)
    assert len(workers_6) == 2, "Test 6 Thất bại: Phải nhận diện được 2 công nhân độc lập"
    pA = workers_6[0]
    pB = workers_6[1]
    print(f"Worker A: Helmet={pA['has_helmet']}, Vest={pA['has_safety_vest']}, Pass={pA['ppe_pass']}")
    print(f"Worker B: Helmet={pB['has_helmet']}, Vest={pB['has_safety_vest']}, Pass={pB['ppe_pass']}")
    assert pA["ppe_pass"] is True, "Worker A phải ĐẠT"
    assert pB["ppe_pass"] is False, "Worker B phải KHÔNG ĐẠT"
    print("-> KẾT QUẢ TEST 6: PASS (Liên kết đúng từng Person độc lập)")

    # --- TEST 7: Kiểm tra Singleton Pattern (Model chỉ load 1 lần) ---
    print("\n--- TEST 7: Singleton & Performance Check ---")
    s1 = ppe_detection_service
    s2 = PPEDetectionService()
    assert s1 is s2, "Test 7 Thất bại: PPEDetectionService phải là Singleton duy nhất"
    assert s1.detector is s2.detector, "Test 7 Thất bại: Detector instance phải dùng chung"

    # Chạy 3 frame liên tiếp để đo latency
    frame_test = np.zeros((480, 640, 3), dtype=np.uint8)
    for i in range(3):
        out = s1.detect_frame(frame_test)
        print(f"Frame {i+1}: inference_time={out['inference_time_ms']} ms, fps={out['fps']}")

    print("-> KẾT QUẢ TEST 7: PASS (Singleton load 1 lần, chạy liên tục ổn định)")

    print("\n" + "=" * 60)
    print("TẤT CẢ 7/7 TEST CASE ĐÃ VƯỢT QUA XUẤT SẮC!")
    print("=" * 60)


if __name__ == "__main__":
    run_ppe_tests()
