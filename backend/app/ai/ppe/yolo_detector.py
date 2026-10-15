"""
PPE Detection Module using YOLO11.
Handles loading YOLO model, inference, spatial association between PPE and persons,
and determining PPE compliance status.
"""

import os
import time
import logging
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple
import cv2
import numpy as np

try:
    from ultralytics import YOLO
except ImportError:
    YOLO = None

logger = logging.getLogger(__name__)

# Chuẩn hoá tên class 5 loại PPE
PPE_CLASSES = {
    "person": "person",
    "helmet": "helmet",
    "safety_vest": "safety_vest",
    "no_helmet": "no_helmet",
    "no_vest": "no_vest",
}

# Màu sắc hiển thị Bounding Box (BGR format cho OpenCV)
CLASS_COLORS = {
    "person": (240, 160, 40),        # Vàng cam
    "helmet": (50, 205, 50),         # Xanh lá
    "safety_vest": (0, 215, 255),    # Vàng kim
    "no_helmet": (0, 0, 255),        # Đỏ
    "no_vest": (30, 105, 255),       # Đỏ cam
    "default": (200, 200, 200)
}

# Ngưỡng tin cậy tối thiểu cho từng class để cân bằng độ nhạy và độ chính xác
CLASS_THRESHOLDS = {
    "helmet": 0.45,       # Mũ bảo hộ
    "no_helmet": 0.40,    # Cảnh báo không mũ
    "safety_vest": 0.45,  # Áo bảo hộ
    "no_vest": 0.40,      # Cảnh báo không áo
    "person": 0.30,       # Người (đặc biệt khi ngồi gần webcam)
    "default": 0.35
}


class PPEDetector:
    """
    Detector sử dụng YOLO để phát hiện người và trang bị bảo hộ lao động (PPE).
    """

    def __init__(self, model_path: str = "models/yolo/best.pt", confidence_threshold: float = 0.35):
        self.model_path = model_path
        self.confidence_threshold = confidence_threshold
        self.model = None
        self.class_names: Dict[int, str] = {}
        self.is_loaded = False
        self._load_model()

    def _load_model(self) -> bool:
        """Tải model YOLO một lần duy nhất."""
        if YOLO is None:
            logger.error("[PPEDetector] Thư viện 'ultralytics' chưa được cài đặt.")
            return False

        if not os.path.exists(self.model_path):
            logger.warning(f"[PPEDetector] Không tìm thấy file model tại: {self.model_path}")
            return False

        try:
            logger.info(f"[PPEDetector] Đang tải YOLO model từ: {self.model_path}")
            self.model = YOLO(self.model_path)
            # Lấy mapping class names từ model
            if hasattr(self.model, "names") and isinstance(self.model.names, dict):
                self.class_names = self.model.names
            elif hasattr(self.model, "model") and hasattr(self.model.model, "names"):
                self.class_names = self.model.model.names
            else:
                self.class_names = {}

            self.is_loaded = True
            logger.info(f"[PPEDetector] Đã tải model thành công. Classes ({len(self.class_names)}): {self.class_names}")
            return True
        except Exception as e:
            logger.error(f"[PPEDetector] Lỗi khi tải YOLO model: {e}", exc_info=True)
            self.model = None
            self.is_loaded = False
            return False

    def get_info(self) -> Dict[str, Any]:
        """Trả về thông tin trạng thái model hiện tại."""
        if not self.is_loaded:
            self._load_model()
        return {
            "model_path": self.model_path,
            "is_loaded": self.is_loaded,
            "confidence_threshold": self.confidence_threshold,
            "classes": self.class_names,
            "num_classes": len(self.class_names)
        }

    def _normalize_class_name(self, raw_name: str) -> str:
        """Chuẩn hóa tên class từ model.names về chuẩn quy ước."""
        cleaned = raw_name.lower().replace("-", "_").replace(" ", "_").strip()
        # Đối chiếu với 5 class chuẩn
        if "no" in cleaned and ("helmet" in cleaned or "hat" in cleaned):
            return "no_helmet"
        if "no" in cleaned and ("vest" in cleaned or "jacket" in cleaned):
            return "no_vest"
        if "helmet" in cleaned or "hat" in cleaned or "hard_hat" in cleaned:
            return "helmet"
        if "vest" in cleaned or "jacket" in cleaned:
            return "safety_vest"
        if "person" in cleaned or "worker" in cleaned or "man" in cleaned or "people" in cleaned:
            return "person"
        return raw_name

    def detect_raw(self, image: np.ndarray) -> List[Dict[str, Any]]:
        """
        Thực hiện inference raw từ ảnh OpenCV (BGR np.ndarray).
        Trả về danh sách detections thô đã lọc theo confidence_threshold.
        """
        if not self.is_loaded or self.model is None:
            # Thử nạp lại nếu trước đó file chưa tồn tại
            if not self._load_model():
                return []


        try:
            min_infer_conf = min(0.25, self.confidence_threshold, *CLASS_THRESHOLDS.values())
            results = self.model(image, conf=min_infer_conf, verbose=False)
            if not results or len(results) == 0:
                return []

            res = results[0]
            boxes = res.boxes
            if boxes is None or len(boxes) == 0:
                return []

            detections = []
            for box in boxes:
                cls_id = int(box.cls[0].item())
                conf = float(box.conf[0].item())
                xyxy = [round(float(c), 1) for c in box.xyxy[0].tolist()]

                raw_class_name = self.class_names.get(cls_id, f"class_{cls_id}")
                normalized_name = self._normalize_class_name(raw_class_name)

                # Lọc bỏ nhiễu: box bao phủ quá lớn khung hình đối với mũ / áo (trừ person)
                img_h, img_w = image.shape[:2]
                box_area = (xyxy[2] - xyxy[0]) * (xyxy[3] - xyxy[1])
                frame_area = max(img_w * img_h, 1)
                if normalized_name != "person" and (box_area / frame_area) > 0.45:
                    continue

                # Lọc theo ngưỡng confidence riêng cho từng class (ngăn false positive cho helmet/vest)
                min_conf = CLASS_THRESHOLDS.get(normalized_name, self.confidence_threshold)
                if conf < min_conf:
                    continue

                detections.append({
                    "class_id": cls_id,
                    "class": normalized_name,
                    "raw_class": raw_class_name,
                    "confidence": round(conf, 4),
                    "bbox": xyxy  # [x1, y1, x2, y2]
                })

            return detections
        except Exception as e:
            logger.error(f"[PPEDetector] Lỗi inference: {e}", exc_info=True)
            return []

    @staticmethod
    def _calc_containment_or_overlap(child_bbox: List[float], parent_bbox: List[float]) -> float:
        """
        Tính tỷ lệ diện tích của child_bbox nằm bên trong parent_bbox (Containment ratio).
        Giá trị từ 0.0 đến 1.0.
        """
        cx1, cy1, cx2, cy2 = child_bbox
        px1, py1, px2, py2 = parent_bbox

        # Tính phần giao nhau
        inter_x1 = max(cx1, px1)
        inter_y1 = max(cy1, py1)
        inter_x2 = min(cx2, px2)
        inter_y2 = min(cy2, py2)

        if inter_x2 <= inter_x1 or inter_y2 <= inter_y1:
            return 0.0

        inter_area = (inter_x2 - inter_x1) * (inter_y2 - inter_y1)
        child_area = max((cx2 - cx1) * (cy2 - cy1), 1.0)
        return inter_area / child_area

    def associate_ppe_to_persons(self, detections: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """
        Liên kết các detection mũ (helmet/no_helmet) và áo (safety_vest/no_vest) vào đúng person tương ứng.
        Sử dụng phân tích không gian (Spatial Heuristics):
        - helmet / no_helmet: Phải nằm ở vùng đầu hoặc lân cận đầu của person (top 45% person box, cho phép trồi lên 20%).
        - safety_vest / no_vest: Phải nằm ở vùng thân của person (từ 15% đến 85% chiều cao person box).
        - Giải quyết mâu thuẫn (Conflict Resolution):
          Nếu một người dính cả 'helmet' và 'no_helmet' (hoặc 'safety_vest' và 'no_vest'),
          sẽ giải quyết dựa trên:
          1. Tỷ lệ nằm trong vùng giải phẫu (spatial containment)
          2. Độ tự tin (confidence score)
        """
        persons = [d for d in detections if d["class"] == "person"]
        ppe_items = [d for d in detections if d["class"] != "person"]

        # Nếu không có person nào
        if not persons:
            return [], ppe_items

        worker_results = []
        assigned_ppe_ids = set()

        for idx, person in enumerate(persons):
            px1, py1, px2, py2 = person["bbox"]
            p_width = max(px2 - px1, 1.0)
            p_height = max(py2 - py1, 1.0)

            # Vùng đầu (cho phép trồi lên 25% và mở rộng ngang 20% để nhận trọn mũ bảo hộ)
            head_zone = [
                px1 - 0.2 * p_width,
                py1 - 0.25 * p_height,
                px2 + 0.2 * p_width,
                py1 + 0.55 * p_height
            ]

            # Vùng thân (ngực & bụng từ 10% đến 95% chiều cao thân)
            body_zone = [
                px1 - 0.2 * p_width,
                py1 + 0.10 * p_height,
                px2 + 0.2 * p_width,
                py1 + 0.95 * p_height
            ]

            associated_helmets = []
            associated_vests = []

            for ppe_idx, item in enumerate(ppe_items):
                bbox = item["bbox"]
                cls = item["class"]

                if cls in ["helmet", "no_helmet"]:
                    containment = self._calc_containment_or_overlap(bbox, head_zone)
                    # Hoặc tâm của bbox nằm trong head_zone
                    center_x = (bbox[0] + bbox[2]) / 2.0
                    center_y = (bbox[1] + bbox[3]) / 2.0
                    in_zone = (head_zone[0] <= center_x <= head_zone[2] and head_zone[1] <= center_y <= head_zone[3])

                    if containment > 0.3 or in_zone:
                        associated_helmets.append({
                            **item,
                            "ppe_index": ppe_idx,
                            "containment": containment
                        })

                elif cls in ["safety_vest", "no_vest"]:
                    containment = self._calc_containment_or_overlap(bbox, body_zone)
                    center_x = (bbox[0] + bbox[2]) / 2.0
                    center_y = (bbox[1] + bbox[3]) / 2.0
                    in_zone = (body_zone[0] <= center_x <= body_zone[2] and body_zone[1] <= center_y <= body_zone[3])

                    if containment > 0.3 or in_zone:
                        associated_vests.append({
                            **item,
                            "ppe_index": ppe_idx,
                            "containment": containment
                        })

            # --- Giải quyết xung đột Helmet ---
            has_helmet = False
            helmet_status_text = "Không phát hiện"
            best_helmet_det = None

            if associated_helmets:
                # Nếu có cả 'helmet' và 'no_helmet', chỉ công nhận 'helmet' nếu có độ tin cậy vượt trội rõ rệt
                positive_helmets = [h for h in associated_helmets if h["class"] == "helmet"]
                negative_helmets = [h for h in associated_helmets if h["class"] == "no_helmet"]

                if positive_helmets and negative_helmets:
                    best_pos = max(positive_helmets, key=lambda x: x["confidence"])
                    best_neg = max(negative_helmets, key=lambda x: x["confidence"])
                    # Để được xem là ĐÃ ĐỘI MŨ khi có cả cảnh báo no_helmet:
                    # helmet phải đạt ít nhất ngưỡng yêu cầu và không kém no_helmet
                    min_helmet_conf = CLASS_THRESHOLDS.get("helmet", 0.45)
                    if best_pos["confidence"] >= min_helmet_conf and best_pos["confidence"] > (best_neg["confidence"] + 0.05):
                        best_helmet = best_pos
                    else:
                        best_helmet = best_neg
                elif positive_helmets:
                    best_helmet = max(positive_helmets, key=lambda x: x["confidence"])
                else:
                    best_helmet = max(negative_helmets, key=lambda x: x["confidence"])

                best_helmet_det = best_helmet
                assigned_ppe_ids.add(best_helmet["ppe_index"])

                if best_helmet["class"] == "helmet":
                    has_helmet = True
                    helmet_status_text = "Có"
                else:
                    has_helmet = False
                    helmet_status_text = "Không (no_helmet)"

            # --- Giải quyết xung đột Safety Vest ---
            has_vest = False
            vest_status_text = "Không phát hiện"
            best_vest_det = None

            if associated_vests:
                positive_vests = [v for v in associated_vests if v["class"] == "safety_vest"]
                negative_vests = [v for v in associated_vests if v["class"] == "no_vest"]

                if positive_vests and negative_vests:
                    best_pos = max(positive_vests, key=lambda x: x["confidence"])
                    best_neg = max(negative_vests, key=lambda x: x["confidence"])
                    # Tương tự: vest phải đạt ngưỡng và không kém no_vest
                    min_vest_conf = CLASS_THRESHOLDS.get("safety_vest", 0.45)
                    if best_pos["confidence"] >= min_vest_conf and best_pos["confidence"] > (best_neg["confidence"] + 0.05):
                        best_vest = best_pos
                    else:
                        best_vest = best_neg
                elif positive_vests:
                    best_vest = max(positive_vests, key=lambda x: x["confidence"])
                else:
                    best_vest = max(negative_vests, key=lambda x: x["confidence"])

                best_vest_det = best_vest
                assigned_ppe_ids.add(best_vest["ppe_index"])

                if best_vest["class"] == "safety_vest":
                    has_vest = True
                    vest_status_text = "Có"
                else:
                    has_vest = False
                    vest_status_text = "Không (no_vest)"

            # Trạng thái PPE của công nhân này
            worker_ppe_pass = bool(has_helmet and has_vest)

            worker_results.append({
                "worker_id": idx + 1,
                "person_bbox": person["bbox"],
                "person_confidence": person["confidence"],
                "has_helmet": has_helmet,
                "has_safety_vest": has_vest,
                "helmet_status": helmet_status_text,
                "safety_vest_status": vest_status_text,
                "ppe_pass": worker_ppe_pass,
                "helmet_detection": best_helmet_det,
                "vest_detection": best_vest_det,
            })

        unassigned_ppe = [
            item for idx, item in enumerate(ppe_items) if idx not in assigned_ppe_ids
        ]

        return worker_results, unassigned_ppe

    def process_frame(self, image: np.ndarray) -> Dict[str, Any]:
        """
        Xử lý toàn diện một frame hình ảnh:
        1. Đo thời gian inference & FPS
        2. Chạy YOLO detection
        3. Phân tích liên kết Person - PPE
        4. Xác định trạng thái PPE tổng thể
        5. Vẽ bounding box và annotations lên ảnh
        """
        start_time = time.perf_counter()

        if image is None or not isinstance(image, np.ndarray) or image.size == 0:
            return {
                "success": False,
                "error": "Ảnh đầu vào không hợp lệ hoặc rỗng",
                "ppe_pass": False,
                "status": "INVALID_IMAGE",
                "status_message": "Ảnh không hợp lệ",
                "detections": [],
                "workers": [],
                "inference_time_ms": 0.0,
                "fps": 0.0,
                "annotated_image": None
            }

        # 1. Inference YOLO
        raw_detections = self.detect_raw(image)

        # 2. Association PPE -> Persons
        workers, unassigned = self.associate_ppe_to_persons(raw_detections)

        # 3. Đánh giá trạng thái PPE toàn cục
        if not workers:
            # Fallback thông minh: Nếu camera webcam chụp nửa người/cận cảnh và model YOLO 
            # nhận diện được mũ hoặc áo trực tiếp nhưng bbox 'person' không được kích hoạt
            has_helmet_item = any(d["class"] == "helmet" for d in unassigned)
            has_no_helmet_item = any(d["class"] == "no_helmet" for d in unassigned)
            has_vest_item = any(d["class"] == "safety_vest" for d in unassigned)
            has_no_vest_item = any(d["class"] == "no_vest" for d in unassigned)

            if unassigned:
                # Có detection mũ/áo trong khung hình
                helmet_overall = has_helmet_item and not has_no_helmet_item
                vest_overall = has_vest_item and not has_no_vest_item
                ppe_pass = helmet_overall and vest_overall
                status = "PASS" if ppe_pass else "FAIL"
                status_message = "PPE: ĐẠT" if ppe_pass else "PPE: KHÔNG ĐẠT"
            else:
                ppe_pass = False
                status = "NO_WORKER"
                status_message = "Không phát hiện công nhân"
                helmet_overall = False
                vest_overall = False
        else:
            # Lọc worker có diện tích hợp lệ (> 5% khung hình hoặc lớn nhất)
            # Worker chính là worker có diện tích bbox lớn nhất
            main_worker = max(
                workers,
                key=lambda w: (w["person_bbox"][2] - w["person_bbox"][0]) * (w["person_bbox"][3] - w["person_bbox"][1])
            )

            helmet_overall = main_worker["has_helmet"]
            vest_overall = main_worker["has_safety_vest"]
            ppe_pass = main_worker["ppe_pass"]

            if ppe_pass:
                status = "PASS"
                status_message = "PPE: ĐẠT"
            else:
                status = "FAIL"
                status_message = "PPE: KHÔNG ĐẠT"

        # 4. Tính thời gian xử lý & FPS
        elapsed_sec = max(time.perf_counter() - start_time, 0.0001)
        inference_time_ms = round(elapsed_sec * 1000, 1)
        fps = round(1.0 / elapsed_sec, 1)

        # 5. Vẽ annotated image
        annotated_img = self.draw_annotations(image, raw_detections, workers, status, status_message, inference_time_ms, fps)

        return {
            "success": True,
            "ppe_pass": ppe_pass,
            "status": status,
            "status_message": status_message,
            "helmet": helmet_overall,
            "safety_vest": vest_overall,
            "workers_count": len(workers),
            "workers": workers,
            "detections": raw_detections,
            "inference_time_ms": inference_time_ms,
            "fps": fps,
            "annotated_image": annotated_img
        }

    def draw_annotations(
        self,
        image: np.ndarray,
        detections: List[Dict[str, Any]],
        workers: List[Dict[str, Any]],
        status: str,
        status_message: str,
        inference_time_ms: float,
        fps: float
    ) -> np.ndarray:
        """
        Vẽ bounding box, nhãn class, độ tự tin và HUD trạng thái PPE lên khung hình.
        """
        annotated = image.copy()
        img_h, img_w = annotated.shape[:2]

        # 1. Vẽ các detection boxes
        for det in detections:
            bbox = det["bbox"]
            cls = det["class"]
            conf = det["confidence"]
            x1, y1, x2, y2 = [int(v) for v in bbox]

            color = CLASS_COLORS.get(cls, CLASS_COLORS["default"])
            thickness = 2 if cls != "person" else 3

            # Vẽ bounding box
            cv2.rectangle(annotated, (x1, y1), (x2, y2), color, thickness)

            # Nhãn class & confidence
            label = f"{cls} {int(conf * 100)}%"
            font = cv2.FONT_HERSHEY_SIMPLEX
            font_scale = 0.55
            font_thick = 2
            (tw, th), baseline = cv2.getTextSize(label, font, font_scale, font_thick)

            # Vị trí nền nhãn
            lbl_y1 = max(y1 - th - 6, 0)
            lbl_y2 = y1
            cv2.rectangle(annotated, (x1, lbl_y1), (x1 + tw + 8, lbl_y2), color, -1)
            cv2.putText(annotated, label, (x1 + 4, lbl_y2 - 4), font, font_scale, (255, 255, 255), font_thick, cv2.LINE_AA)

        # 2. Vẽ Banner HUD trạng thái PPE trên cùng
        banner_h = 46
        overlay = annotated.copy()
        cv2.rectangle(overlay, (0, 0), (img_w, banner_h), (15, 23, 42), -1)
        cv2.addWeighted(overlay, 0.8, annotated, 0.2, 0, annotated)

        # Quyết định màu sắc HUD badge
        if status == "PASS":
            badge_color = (46, 204, 113)  # Xanh lục
            badge_text = "PPE: DAT"
        elif status == "FAIL":
            badge_color = (60, 60, 230)   # Đỏ
            badge_text = "PPE: KHONG DAT"
        else:
            badge_color = (180, 180, 180) # Xám
            badge_text = "KHONG CO CONG NHAN"

        # Vẽ badge
        cv2.rectangle(annotated, (10, 8), (210, banner_h - 8), badge_color, -1)
        cv2.putText(annotated, badge_text, (18, 29), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2, cv2.LINE_AA)

        # Thông số FPS và Inference Time
        metrics_text = f"{inference_time_ms} ms | {fps} FPS"
        cv2.putText(annotated, metrics_text, (img_w - 180, 29), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (56, 189, 248), 1, cv2.LINE_AA)

        return annotated
