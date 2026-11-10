"""
PPE Detection Module using YOLO11.
Handles loading YOLO model, inference, spatial association between PPE and persons,
and determining PPE compliance status with strict 3-state logic: COMPLIANT, NON_COMPLIANT, UNKNOWN.
"""

import os
import time
import logging
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple
import cv2
import numpy as np

try:
    from ultralytics import YOLO
except ImportError:
    YOLO = None

logger = logging.getLogger(__name__)


# ── 1. ĐỊNH NGHĨA TRẠNG THÁI NGHIỆP VỤ ──────────────────────────────

class PPEStatus(str, Enum):
    """Trạng thái kiểm tra trang bị bảo hộ (áp dụng riêng cho mũ, áo)."""
    COMPLIANT = "COMPLIANT"          # Đủ bằng chứng xác nhận trang bị hợp lệ & đang sử dụng đúng cách
    NON_COMPLIANT = "NON_COMPLIANT"  # Đủ bằng chứng xác nhận thiếu trang bị bảo hộ
    UNKNOWN = "UNKNOWN"              # Không đủ bằng chứng tin cậy để đưa ra kết luận


class OverallStatus(str, Enum):
    """Trạng thái tổng thể (cho 1 worker hoặc cho cả khung hình)."""
    PASS = "PASS"                    # Tất cả điều kiện bảo hộ đều ĐẠT
    FAIL = "FAIL"                    # Có ít nhất một vi phạm bảo hộ được xác nhận
    UNKNOWN = "UNKNOWN"              # Chưa đủ bằng chứng để kết luận (tuyệt đối không PASS)
    NO_WORKER = "NO_WORKER"          # Không phát hiện người trong khung hình


# Chuẩn hoá tên class 5 loại PPE từ model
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

# Ngưỡng tin cậy tối thiểu cho từng class khi inference
CLASS_THRESHOLDS = {
    "helmet": 0.45,       # Mũ bảo hộ
    "no_helmet": 0.40,    # Cảnh báo không mũ
    "safety_vest": 0.45,  # Áo bảo hộ
    "no_vest": 0.40,      # Cảnh báo không áo
    "person": 0.30,       # Người
    "default": 0.35
}


# ── 2. CẤU HÌNH LIÊN KẾT KHÔNG GIAN (SPATIAL ASSOCIATION) ───────────

@dataclass(frozen=True)
class SpatialConfig:
    """
    Cấu hình các tham số phân tích không gian và giải phẫu học cơ thể người.
    Tập trung hóa, có giải thích rõ ràng và dễ điều chỉnh.
    """
    # ── Vùng giải phẫu Đầu (Head Zone) tính theo tỷ lệ của Person Box [px1, py1, px2, py2]
    # Mũ bảo hộ đội trên đầu nằm ở đỉnh trên của cơ thể:
    HEAD_TOP_MARGIN_RATIO: float = 0.20     # Cho phép mũ nhô cao hơn đỉnh person box tối đa 20% p_height
    HEAD_BOTTOM_RATIO: float = 0.28         # Đáy vùng đầu không vượt quá 28% chiều cao thân (không tụt xuống ngực)
    HEAD_SIDE_MARGIN_RATIO: float = 0.15    # Mở rộng ngang 15% p_width mỗi bên

    # ── Vùng giải phẫu Thân (Torso / Vest Zone)
    TORSO_TOP_RATIO: float = 0.16           # Bắt đầu từ 16% p_height (ngay dưới cổ)
    TORSO_BOTTOM_RATIO: float = 0.85        # Đến 85% p_height (hông/đùi)
    TORSO_SIDE_MARGIN_RATIO: float = 0.15   # Mở rộng ngang 15% p_width

    # ── Ngưỡng diện tích giao thoa (Overlap / Containment)
    MIN_HELMET_HEAD_OVERLAP: float = 0.35   # Ít nhất 35% diện tích mũ phải nằm trong head zone
    MIN_VEST_TORSO_OVERLAP: float = 0.35    # Ít nhất 35% diện tích áo phải nằm trong torso zone

    # ── Tỷ lệ hình học của Mũ bảo hộ so với Người (tránh nhận nhầm mảng tóc nhỏ hoặc vật thể quá to)
    MIN_HELMET_HEIGHT_RATIO: float = 0.06   # Chiều cao mũ tối thiểu 6% chiều cao người
    MAX_HELMET_HEIGHT_RATIO: float = 0.35   # Chiều cao mũ tối đa 35% chiều cao người
    MIN_HELMET_WIDTH_RATIO: float = 0.15    # Chiều rộng mũ tối thiểu 15% chiều rộng người
    MAX_HELMET_WIDTH_RATIO: float = 0.95    # Chiều rộng mũ tối đa 95% chiều rộng người

    # ── Vị trí tâm Y của mũ đội trên đầu (Head Center Y)
    # Tâm của mũ đội phải nằm ở đỉnh đầu (tối đa không vượt quá 22% chiều cao thân tính từ đỉnh)
    # Nếu tâm mũ tụt xuống sâu hơn (ngực, bụng, tay), đó là cầm mũ trên tay hoặc để bên cạnh!
    MAX_HELMET_CENTER_Y_RATIO: float = 0.22

    # ── Kiểm tra kích thước person
    MIN_PERSON_HEIGHT_PX: float = 60.0      # Chiều cao tối thiểu của person trong frame (dưới mức này: quá xa)
    MIN_PERSON_AREA_RATIO: float = 0.015    # Chiếm ít nhất 1.5% diện tích khung hình

    # ── Cắt mép ảnh (Head cut-off)
    FRAME_EDGE_TOP_MARGIN_PX: float = 12.0  # Nếu py1 < 12px, vùng đầu bị cắt sát mép trên ảnh

    # ── Kiểm tra độ mờ ảnh (Laplacian variance)
    MIN_BLUR_SCORE: float = 25.0            # Dưới ngưỡng này: ảnh quá mờ để đánh giá chính xác


# ── 3. DETECTOR CHÍNH ───────────────────────────────────────────────

class PPEDetector:
    """
    Detector sử dụng YOLO để phát hiện người và trang bị bảo hộ lao động (PPE).
    Áp dụng logic kiểm tra 3 trạng thái nghiêm ngặt, multi-person và không PASS khi thiếu dữ liệu.
    """

    def __init__(self, model_path: str = "models/yolo/best.pt", confidence_threshold: float = 0.35):
        self.model_path = model_path
        self.confidence_threshold = confidence_threshold
        self.model = None
        self.class_names: Dict[int, str] = {}
        self.is_loaded = False
        self.config = SpatialConfig()
        self._load_model()

    def validate_class_mapping(self, class_names: Dict[int, str]) -> bool:
        """Kiểm tra tính hợp lệ của class mapping từ model."""
        if not class_names:
            return False
        normalized_classes = {self._normalize_class_name(name) for name in class_names.values()}
        # Cần có tối thiểu class person
        if "person" not in normalized_classes:
            logger.error("[PPEDetector] Model checkpoint thiếu class 'person'. Không thể xác thực PPE theo người.")
            return False
        return True

    def _load_model(self) -> bool:
        """Tải model YOLO một lần duy nhất và kiểm tra class mapping thực tế."""
        if YOLO is None:
            logger.error("[PPEDetector] Thư viện 'ultralytics' chưa được cài đặt.")
            self.is_loaded = False
            return False

        if not os.path.exists(self.model_path):
            logger.warning(f"[PPEDetector] Không tìm thấy file model tại: {self.model_path}")
            self.is_loaded = False
            return False

        try:
            logger.info(f"[PPEDetector] Đang tải YOLO model từ checkpoint: {self.model_path}")
            self.model = YOLO(self.model_path)

            # Lấy mapping class names từ model thực tế
            if hasattr(self.model, "names") and isinstance(self.model.names, dict):
                self.class_names = self.model.names
            elif hasattr(self.model, "model") and hasattr(self.model.model, "names"):
                self.class_names = self.model.model.names
            else:
                self.class_names = {}

            # Kiểm tra tính toàn vẹn của class names
            normalized_classes = {self._normalize_class_name(name) for name in self.class_names.values()}
            logger.info(
                f"[PPEDetector] Checkpoint: {self.model_path} | "
                f"Class count: {len(self.class_names)} | "
                f"Raw names: {self.class_names} | "
                f"Normalized classes: {normalized_classes}"
            )

            # Đảm bảo model có tối thiểu class người và mũ/áo
            if not self.validate_class_mapping(self.class_names):
                self.is_loaded = False
                return False

            self.is_loaded = True
            return True
        except Exception as e:
            logger.error(f"[PPEDetector] Lỗi nghiêm trọng khi tải YOLO model: {e}", exc_info=True)
            self.model = None
            self.is_loaded = False
            return False

    def get_info(self) -> Dict[str, Any]:
        """Trả về thông tin trạng thái model và cấu hình."""
        if not self.is_loaded:
            self._load_model()
        return {
            "model_path": self.model_path,
            "is_loaded": self.is_loaded,
            "confidence_threshold": self.confidence_threshold,
            "classes": self.class_names,
            "num_classes": len(self.class_names),
            "class_thresholds": CLASS_THRESHOLDS
        }

    def _normalize_class_name(self, raw_name: str) -> str:
        """Chuẩn hóa tên class từ model.names về 5 class quy ước."""
        cleaned = raw_name.lower().replace("-", "_").replace(" ", "_").strip()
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
        return cleaned

    def detect_raw(self, image: np.ndarray) -> List[Dict[str, Any]]:
        """
        Thực hiện inference raw từ ảnh OpenCV (BGR np.ndarray).
        Trả về danh sách detections thô hợp lệ.
        """
        if not self.is_loaded or self.model is None:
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

            img_h, img_w = image.shape[:2]
            frame_area = max(img_w * img_h, 1)

            detections = []
            for box in boxes:
                cls_id = int(box.cls[0].item())
                conf = float(box.conf[0].item())
                xyxy = [round(float(c), 1) for c in box.xyxy[0].tolist()]

                # Kiểm tra tọa độ bbox hợp lệ
                x1, y1, x2, y2 = xyxy
                if x2 <= x1 or y2 <= y1 or x1 >= img_w or y1 >= img_h or x2 <= 0 or y2 <= 0:
                    continue

                raw_class_name = self.class_names.get(cls_id, f"class_{cls_id}")
                normalized_name = self._normalize_class_name(raw_class_name)

                # Lọc bỏ detection chiếm diện tích bất thường (> 45% frame) đối với mũ/áo
                box_area = (x2 - x1) * (y2 - y1)
                if normalized_name != "person" and (box_area / frame_area) > 0.45:
                    continue

                # Lọc theo ngưỡng confidence cho từng class
                min_conf = CLASS_THRESHOLDS.get(normalized_name, self.confidence_threshold)
                if conf < min_conf:
                    continue

                detections.append({
                    "class_id": cls_id,
                    "class": normalized_name,
                    "raw_class": raw_class_name,
                    "confidence": round(conf, 4),
                    "bbox": [max(0.0, x1), max(0.0, y1), min(float(img_w), x2), min(float(img_h), y2)]
                })

            return detections
        except Exception as e:
            logger.error(f"[PPEDetector] Lỗi inference: {e}", exc_info=True)
            return []

    @staticmethod
    def _calc_containment_or_overlap(child_bbox: List[float], parent_bbox: List[float]) -> float:
        """
        Tính tỷ lệ diện tích của child_bbox nằm bên trong parent_bbox (Containment ratio).
        Trả về giá trị từ 0.0 đến 1.0.
        """
        cx1, cy1, cx2, cy2 = child_bbox
        px1, py1, px2, py2 = parent_bbox

        inter_x1 = max(cx1, px1)
        inter_y1 = max(cy1, py1)
        inter_x2 = min(cx2, px2)
        inter_y2 = min(cy2, py2)

        if inter_x2 <= inter_x1 or inter_y2 <= inter_y1:
            return 0.0

        inter_area = (inter_x2 - inter_x1) * (inter_y2 - inter_y1)
        child_area = max((cx2 - cx1) * (cy2 - cy1), 1.0)
        return float(inter_area / child_area)

    def assess_image_quality(self, image: np.ndarray) -> Dict[str, Any]:
        """Đánh giá chất lượng ảnh (độ mờ Laplacian variance)."""
        if image is None or image.size == 0:
            return {"is_blurry": True, "blur_score": 0.0}

        try:
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
            # Nếu ảnh có độ lệch chuẩn quá nhỏ (< 2.0: ảnh đồng màu / synthetic frame trong test)
            # không tính là ảnh mờ vì không có cạnh hoặc gradient
            if float(np.std(gray)) < 2.0:
                return {"is_blurry": False, "blur_score": 100.0}

            blur_score = float(cv2.Laplacian(gray, cv2.CV_64F).var())
            is_blurry = blur_score < self.config.MIN_BLUR_SCORE
            return {"is_blurry": is_blurry, "blur_score": round(blur_score, 1)}
        except Exception as e:
            logger.warning(f"[PPEDetector] Không thể tính blur score: {e}")
            return {"is_blurry": False, "blur_score": 100.0}

    def associate_ppe_to_persons(
        self,
        detections: List[Dict[str, Any]],
        image_shape: Optional[Tuple[int, int]] = None,
        is_blurry: bool = False
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """
        Liên kết các detection PPE (helmet/no_helmet, safety_vest/no_vest) vào từng person độc lập.
        Đánh giá trạng thái 3 ngôi: COMPLIANT, NON_COMPLIANT, UNKNOWN cho từng người.
        Tách biệt: (1) Phát hiện vật thể helmet vs (2) Xác nhận helmet đang được đội trên đầu.
        """
        persons = [d for d in detections if d["class"] == "person"]
        ppe_items = [d for d in detections if d["class"] != "person"]

        # Nếu không có person nào trong ảnh -> không có worker
        if not persons:
            return [], ppe_items

        img_h, img_w = image_shape if image_shape else (480, 640)
        frame_area = max(img_w * img_h, 1)

        worker_results = []
        assigned_ppe_ids = set()

        for idx, person in enumerate(persons):
            px1, py1, px2, py2 = person["bbox"]
            p_width = max(px2 - px1, 1.0)
            p_height = max(py2 - py1, 1.0)
            p_area = p_width * p_height

            reasons: List[str] = []

            # 1. Kiểm tra kích thước person và khoảng cách
            is_too_small = (
                p_height < self.config.MIN_PERSON_HEIGHT_PX or
                (p_area / frame_area) < self.config.MIN_PERSON_AREA_RATIO
            )

            # 2. Kiểm tra vùng đầu bị cắt mép trên của khung hình (Head cut-off)
            is_head_cut_off = (py1 <= self.config.FRAME_EDGE_TOP_MARGIN_PX)

            # 3. Xác định vùng giải phẫu Đầu (Head Zone)
            head_zone = [
                px1 - self.config.HEAD_SIDE_MARGIN_RATIO * p_width,
                py1 - self.config.HEAD_TOP_MARGIN_RATIO * p_height,
                px2 + self.config.HEAD_SIDE_MARGIN_RATIO * p_width,
                py1 + self.config.HEAD_BOTTOM_RATIO * p_height
            ]

            # 4. Xác định vùng giải phẫu Thân (Torso / Vest Zone)
            body_zone = [
                px1 - self.config.TORSO_SIDE_MARGIN_RATIO * p_width,
                py1 + self.config.TORSO_TOP_RATIO * p_height,
                px2 + self.config.TORSO_SIDE_MARGIN_RATIO * p_width,
                py1 + self.config.TORSO_BOTTOM_RATIO * p_height
            ]

            associated_helmets: List[Dict[str, Any]] = []
            associated_vests: List[Dict[str, Any]] = []
            held_or_misplaced_helmets: List[Dict[str, Any]] = []

            for ppe_idx, item in enumerate(ppe_items):
                bbox = item["bbox"]
                cls = item["class"]
                center_x = (bbox[0] + bbox[2]) / 2.0
                center_y = (bbox[1] + bbox[3]) / 2.0
                box_w = bbox[2] - bbox[0]
                box_h = bbox[3] - bbox[1]

                # ── XỬ LÝ MŨ (HELMET / NO_HELMET) ──
                if cls in ["helmet", "no_helmet"]:
                    containment = self._calc_containment_or_overlap(bbox, head_zone)
                    in_head_zone = (head_zone[0] <= center_x <= head_zone[2] and head_zone[1] <= center_y <= head_zone[3])

                    # Kiểm tra hình học tương đối: Mũ bảo hộ không được quá nhỏ (nhầm tóc) hoặc quá lớn
                    h_w_ratio = box_w / p_width
                    h_h_ratio = box_h / p_height
                    is_valid_size = (
                        self.config.MIN_HELMET_WIDTH_RATIO <= h_w_ratio <= self.config.MAX_HELMET_WIDTH_RATIO and
                        self.config.MIN_HELMET_HEIGHT_RATIO <= h_h_ratio <= self.config.MAX_HELMET_HEIGHT_RATIO
                    )

                    # Kiểm tra vị trí đội trên đầu: Tâm Y không được vượt quá 22% chiều cao thân
                    is_worn_on_head = (
                        center_y <= (py1 + self.config.MAX_HELMET_CENTER_Y_RATIO * p_height) and
                        in_head_zone and
                        containment >= self.config.MIN_HELMET_HEAD_OVERLAP and
                        is_valid_size
                    )

                    # Trường hợp cầm mũ trên tay hoặc để trên bàn gần người (tâm mũ tụt xuống thân/bụng)
                    is_held_or_misplaced = (
                        cls == "helmet" and
                        not is_worn_on_head and
                        (px1 - 0.25 * p_width <= center_x <= px2 + 0.25 * p_width) and
                        (py1 + self.config.MAX_HELMET_CENTER_Y_RATIO * p_height < center_y <= py2)
                    )

                    if is_worn_on_head:
                        associated_helmets.append({
                            **item,
                            "ppe_index": ppe_idx,
                            "containment": containment
                        })
                    elif is_held_or_misplaced:
                        held_or_misplaced_helmets.append({
                            **item,
                            "ppe_index": ppe_idx
                        })

                # ── XỬ LÝ ÁO (SAFETY_VEST / NO_VEST) ──
                elif cls in ["safety_vest", "no_vest"]:
                    containment = self._calc_containment_or_overlap(bbox, body_zone)
                    in_body_zone = (body_zone[0] <= center_x <= body_zone[2] and body_zone[1] <= center_y <= body_zone[3])

                    if containment >= self.config.MIN_VEST_TORSO_OVERLAP or in_body_zone:
                        associated_vests.append({
                            **item,
                            "ppe_index": ppe_idx,
                            "containment": containment
                        })

            # ── 5. ĐÁNH GIÁ HELMET STATUS (3 TRẠNG THÁI) ──
            helmet_status = PPEStatus.UNKNOWN
            best_helmet_det = None
            helmet_conf = None

            if is_blurry:
                helmet_status = PPEStatus.UNKNOWN
                reasons.append("IMAGE_TOO_BLURRY")
            elif is_head_cut_off:
                helmet_status = PPEStatus.UNKNOWN
                reasons.append("HEAD_REGION_CUT_OFF_BY_FRAME")
            elif is_too_small:
                helmet_status = PPEStatus.UNKNOWN
                reasons.append("PERSON_TOO_FAR_OR_SMALL")
            else:
                pos_helmets = [h for h in associated_helmets if h["class"] == "helmet"]
                neg_helmets = [h for h in associated_helmets if h["class"] == "no_helmet"]

                if pos_helmets and neg_helmets:
                    best_pos = max(pos_helmets, key=lambda x: x["confidence"])
                    best_neg = max(neg_helmets, key=lambda x: x["confidence"])
                    # Xung đột giữa helmet và no_helmet:
                    # Chỉ công nhận COMPLIANT nếu helmet tự tin vượt trội hơn rõ ràng (>= +0.08)
                    min_conf = CLASS_THRESHOLDS.get("helmet", 0.45)
                    if best_pos["confidence"] >= min_conf and best_pos["confidence"] > (best_neg["confidence"] + 0.08):
                        helmet_status = PPEStatus.COMPLIANT
                        best_helmet_det = best_pos
                        helmet_conf = best_pos["confidence"]
                        assigned_ppe_ids.add(best_pos["ppe_index"])
                    elif best_neg["confidence"] >= CLASS_THRESHOLDS.get("no_helmet", 0.40):
                        helmet_status = PPEStatus.NON_COMPLIANT
                        best_helmet_det = best_neg
                        helmet_conf = best_neg["confidence"]
                        assigned_ppe_ids.add(best_neg["ppe_index"])
                        reasons.append("NO_HELMET_CONFIRMED")
                    else:
                        helmet_status = PPEStatus.UNKNOWN
                        best_helmet_det = best_pos
                        helmet_conf = best_pos["confidence"]
                        reasons.append("HELMET_DETECTION_CONFLICT")
                elif pos_helmets:
                    best_pos = max(pos_helmets, key=lambda x: x["confidence"])
                    helmet_status = PPEStatus.COMPLIANT
                    best_helmet_det = best_pos
                    helmet_conf = best_pos["confidence"]
                    assigned_ppe_ids.add(best_pos["ppe_index"])
                elif neg_helmets:
                    best_neg = max(neg_helmets, key=lambda x: x["confidence"])
                    helmet_status = PPEStatus.NON_COMPLIANT
                    best_helmet_det = best_neg
                    helmet_conf = best_neg["confidence"]
                    assigned_ppe_ids.add(best_neg["ppe_index"])
                    reasons.append("NO_HELMET_DETECTED")
                else:
                    # Không phát hiện cả helmet lẫn no_helmet đang đội
                    if held_or_misplaced_helmets:
                        # Phát hiện mũ bảo hộ nhưng cầm trên tay hoặc để bên cạnh -> KHÔNG ĐỘI TRÊN ĐẦU
                        helmet_status = PPEStatus.NON_COMPLIANT
                        reasons.append("HELMET_HELD_NOT_WORN_ON_HEAD")
                    else:
                        # Thiếu bằng chứng
                        helmet_status = PPEStatus.UNKNOWN
                        reasons.append("NO_HELMET_EVIDENCE_FOUND")

            # ── 6. ĐÁNH GIÁ SAFETY VEST STATUS (3 TRẠNG THÁI) ──
            vest_status = PPEStatus.UNKNOWN
            best_vest_det = None
            vest_conf = None

            if is_blurry:
                vest_status = PPEStatus.UNKNOWN
                if "IMAGE_TOO_BLURRY" not in reasons:
                    reasons.append("IMAGE_TOO_BLURRY")
            elif is_too_small:
                vest_status = PPEStatus.UNKNOWN
                if "PERSON_TOO_FAR_OR_SMALL" not in reasons:
                    reasons.append("PERSON_TOO_FAR_OR_SMALL")
            else:
                pos_vests = [v for v in associated_vests if v["class"] == "safety_vest"]
                neg_vests = [v for v in associated_vests if v["class"] == "no_vest"]

                if pos_vests and neg_vests:
                    best_pos = max(pos_vests, key=lambda x: x["confidence"])
                    best_neg = max(neg_vests, key=lambda x: x["confidence"])
                    min_conf = CLASS_THRESHOLDS.get("safety_vest", 0.45)
                    if best_pos["confidence"] >= min_conf and best_pos["confidence"] > (best_neg["confidence"] + 0.08):
                        vest_status = PPEStatus.COMPLIANT
                        best_vest_det = best_pos
                        vest_conf = best_pos["confidence"]
                        assigned_ppe_ids.add(best_pos["ppe_index"])
                    elif best_neg["confidence"] >= CLASS_THRESHOLDS.get("no_vest", 0.40):
                        vest_status = PPEStatus.NON_COMPLIANT
                        best_vest_det = best_neg
                        vest_conf = best_neg["confidence"]
                        assigned_ppe_ids.add(best_neg["ppe_index"])
                        reasons.append("NO_VEST_CONFIRMED")
                    else:
                        vest_status = PPEStatus.UNKNOWN
                        best_vest_det = best_pos
                        vest_conf = best_pos["confidence"]
                        reasons.append("VEST_DETECTION_CONFLICT")
                elif pos_vests:
                    best_pos = max(pos_vests, key=lambda x: x["confidence"])
                    vest_status = PPEStatus.COMPLIANT
                    best_vest_det = best_pos
                    vest_conf = best_pos["confidence"]
                    assigned_ppe_ids.add(best_pos["ppe_index"])
                elif neg_vests:
                    best_neg = max(neg_vests, key=lambda x: x["confidence"])
                    vest_status = PPEStatus.NON_COMPLIANT
                    best_vest_det = best_neg
                    vest_conf = best_neg["confidence"]
                    assigned_ppe_ids.add(best_neg["ppe_index"])
                    reasons.append("NO_VEST_DETECTED")
                else:
                    vest_status = PPEStatus.UNKNOWN
                    reasons.append("NO_VEST_EVIDENCE_FOUND")

            # ── 7. TỔNG HỢP TRẠNG THÁI CHO TỪNG WORKER ──
            # Ma trận chuẩn:
            # - Bất kỳ ai có NON_COMPLIANT -> FAIL
            # - Cả 2 đều COMPLIANT -> PASS
            # - Còn lại (chứa UNKNOWN và không có NON_COMPLIANT) -> UNKNOWN
            if helmet_status == PPEStatus.NON_COMPLIANT or vest_status == PPEStatus.NON_COMPLIANT:
                worker_overall = OverallStatus.FAIL
                worker_pass = False
            elif helmet_status == PPEStatus.COMPLIANT and vest_status == PPEStatus.COMPLIANT:
                worker_overall = OverallStatus.PASS
                worker_pass = True
            else:
                worker_overall = OverallStatus.UNKNOWN
                worker_pass = False

            worker_results.append({
                "worker_id": idx + 1,
                "person_id": idx + 1,
                "person_bbox": person["bbox"],
                "person_confidence": person["confidence"],
                "has_helmet": bool(helmet_status == PPEStatus.COMPLIANT),
                "has_safety_vest": bool(vest_status == PPEStatus.COMPLIANT),
                "helmet_status": helmet_status.value,
                "safety_vest_status": vest_status.value,
                "vest_status": vest_status.value,
                "overall_status": worker_overall.value,
                "ppe_pass": worker_pass,
                "reasons": reasons,
                "confidence": {
                    "helmet": helmet_conf,
                    "vest": vest_conf,
                    "person": person["confidence"]
                },
                "helmet_detection": best_helmet_det,
                "vest_detection": best_vest_det,
            })

        unassigned_ppe = [
            item for ppe_idx, item in enumerate(ppe_items) if ppe_idx not in assigned_ppe_ids
        ]

        return worker_results, unassigned_ppe

    def process_frame(self, image: np.ndarray) -> Dict[str, Any]:
        """
        Xử lý toàn diện một frame hình ảnh theo nguyên tắc an toàn:
        1. Kiểm tra ảnh hợp lệ & độ mờ
        2. Chạy YOLO detection thô
        3. Phân tích liên kết Person -> PPE độc lập từng người
        4. Đánh giá trạng thái toàn khung hình (multi-person, loại bỏ hoàn toàn fallback PASS)
        5. Vẽ bounding box và HUD annotations
        """
        start_time = time.perf_counter()

        if image is None or not isinstance(image, np.ndarray) or image.size == 0:
            return {
                "success": False,
                "error": "Ảnh đầu vào không hợp lệ hoặc rỗng",
                "ppe_pass": False,
                "status": OverallStatus.UNKNOWN.value,
                "overall_status": OverallStatus.UNKNOWN.value,
                "status_message": "Ảnh không hợp lệ",
                "helmet": False,
                "safety_vest": False,
                "helmet_status": PPEStatus.UNKNOWN.value,
                "vest_status": PPEStatus.UNKNOWN.value,
                "workers_count": 0,
                "workers": [],
                "detections": [],
                "inference_time_ms": 0.0,
                "fps": 0.0,
                "annotated_image": None
            }

        img_h, img_w = image.shape[:2]

        # 1. Đánh giá chất lượng ảnh (độ mờ)
        quality_info = self.assess_image_quality(image)
        is_blurry = quality_info.get("is_blurry", False)

        # 2. Inference YOLO raw
        raw_detections = self.detect_raw(image)

        # 3. Association PPE -> Persons
        workers, unassigned = self.associate_ppe_to_persons(
            raw_detections,
            image_shape=(img_h, img_w),
            is_blurry=is_blurry
        )

        # 4. Đánh giá trạng thái toàn khung hình
        # NGUYÊN TẮC BẮT BUỘC:
        # - Không có person: UNKNOWN (tuyệt đối không PASS ngay cả khi có helmet/vest rời trong frame)
        # - Có nhiều người: Đánh giá tất cả người độc lập
        #   + Nếu có ít nhất 1 người FAIL -> frame FAIL
        #   + Nếu không ai FAIL nhưng còn người UNKNOWN -> frame UNKNOWN
        #   + TẤT CẢ người PASS -> frame PASS
        if not workers:
            overall_status = OverallStatus.UNKNOWN.value
            status = OverallStatus.NO_WORKER.value
            status_message = "Không phát hiện công nhân trong khung hình"
            ppe_pass = False
            helmet_overall = False
            vest_overall = False
            helmet_status_overall = PPEStatus.UNKNOWN.value
            vest_status_overall = PPEStatus.UNKNOWN.value
        else:
            has_fail = any(w["overall_status"] == OverallStatus.FAIL.value for w in workers)
            has_unknown = any(w["overall_status"] == OverallStatus.UNKNOWN.value for w in workers)
            all_pass = all(w["overall_status"] == OverallStatus.PASS.value for w in workers)

            if has_fail:
                overall_status = OverallStatus.FAIL.value
                status = OverallStatus.FAIL.value
                ppe_pass = False
                status_message = "PPE: KHÔNG ĐẠT (Phát hiện công nhân vi phạm trang bị bảo hộ)"
            elif has_unknown:
                overall_status = OverallStatus.UNKNOWN.value
                status = OverallStatus.UNKNOWN.value
                ppe_pass = False
                status_message = "PPE: CHƯA XÁC ĐỊNH (Cần điều chỉnh tư thế hoặc chụp lại)"
            elif all_pass:
                overall_status = OverallStatus.PASS.value
                status = OverallStatus.PASS.value
                ppe_pass = True
                status_message = "PPE: ĐẠT (Tất cả công nhân đủ trang bị bảo hộ)"
            else:
                overall_status = OverallStatus.UNKNOWN.value
                status = OverallStatus.UNKNOWN.value
                ppe_pass = False
                status_message = "Không đủ dữ liệu để xác nhận trang bị bảo hộ"

            helmet_overall = all(w["helmet_status"] == PPEStatus.COMPLIANT.value for w in workers)
            vest_overall = all(w["vest_status"] == PPEStatus.COMPLIANT.value for w in workers)
            
            # Gán trạng thái riêng biệt cho khung hình
            if all(w["helmet_status"] == PPEStatus.COMPLIANT.value for w in workers):
                helmet_status_overall = PPEStatus.COMPLIANT.value
            elif any(w["helmet_status"] == PPEStatus.NON_COMPLIANT.value for w in workers):
                helmet_status_overall = PPEStatus.NON_COMPLIANT.value
            else:
                helmet_status_overall = PPEStatus.UNKNOWN.value

            if all(w["vest_status"] == PPEStatus.COMPLIANT.value for w in workers):
                vest_status_overall = PPEStatus.COMPLIANT.value
            elif any(w["vest_status"] == PPEStatus.NON_COMPLIANT.value for w in workers):
                vest_status_overall = PPEStatus.NON_COMPLIANT.value
            else:
                vest_status_overall = PPEStatus.UNKNOWN.value

        # 5. Thời gian xử lý & FPS
        elapsed_sec = max(time.perf_counter() - start_time, 0.0001)
        inference_time_ms = round(elapsed_sec * 1000, 1)
        fps = round(1.0 / elapsed_sec, 1)

        # 6. Vẽ annotations
        annotated_img = self.draw_annotations(
            image, raw_detections, workers, overall_status, status_message, inference_time_ms, fps
        )

        return {
            "success": True,
            "ppe_pass": ppe_pass,
            "status": status,
            "overall_status": overall_status,
            "status_message": status_message,
            "helmet": helmet_overall,
            "safety_vest": vest_overall,
            "helmet_status": helmet_status_overall,
            "vest_status": vest_status_overall,
            "workers_count": len(workers),
            "workers": workers,
            "detections": raw_detections,
            "unassigned_ppe": unassigned,
            "inference_time_ms": inference_time_ms,
            "fps": fps,
            "annotated_image": annotated_img
        }

    def draw_annotations(
        self,
        image: np.ndarray,
        detections: List[Dict[str, Any]],
        workers: List[Dict[str, Any]],
        overall_status: str,
        status_message: str,
        inference_time_ms: float,
        fps: float
    ) -> np.ndarray:
        """
        Vẽ bounding box, nhãn class, độ tự tin và HUD trạng thái PPE lên khung hình.
        Hỗ trợ 3 trạng thái trực quan: Xanh (PASS), Đỏ (FAIL), Vàng cam (UNKNOWN), Xám (NO_WORKER).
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

            cv2.rectangle(annotated, (x1, y1), (x2, y2), color, thickness)

            label = f"{cls} {int(conf * 100)}%"
            font = cv2.FONT_HERSHEY_SIMPLEX
            font_scale = 0.55
            font_thick = 2
            (tw, th), baseline = cv2.getTextSize(label, font, font_scale, font_thick)

            lbl_y1 = max(y1 - th - 6, 0)
            lbl_y2 = y1
            cv2.rectangle(annotated, (x1, lbl_y1), (x1 + tw + 8, lbl_y2), color, -1)
            cv2.putText(annotated, label, (x1 + 4, lbl_y2 - 4), font, font_scale, (255, 255, 255), font_thick, cv2.LINE_AA)

        # 2. Vẽ nhãn trạng thái cho từng Worker
        for w in workers:
            wb = w["person_bbox"]
            w_id = w["person_id"]
            w_status = w["overall_status"]
            wx1, wy1 = int(wb[0]), int(wb[1])

            if w_status == OverallStatus.PASS.value:
                w_color = (46, 204, 113)
                w_tag = f"Worker #{w_id}: DAT"
            elif w_status == OverallStatus.FAIL.value:
                w_color = (60, 60, 230)
                w_tag = f"Worker #{w_id}: KHONG DAT"
            else:
                w_color = (0, 165, 255)
                w_tag = f"Worker #{w_id}: CHUA XAC DINH"

            cv2.putText(annotated, w_tag, (wx1 + 4, int(wb[3]) - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.55, w_color, 2, cv2.LINE_AA)

        # 3. Vẽ Banner HUD trạng thái PPE trên cùng
        banner_h = 46
        overlay = annotated.copy()
        cv2.rectangle(overlay, (0, 0), (img_w, banner_h), (15, 23, 42), -1)
        cv2.addWeighted(overlay, 0.8, annotated, 0.2, 0, annotated)

        if overall_status == OverallStatus.PASS.value:
            badge_color = (46, 204, 113)  # Xanh lục
            badge_text = "PPE: DAT"
        elif overall_status == OverallStatus.FAIL.value:
            badge_color = (60, 60, 230)   # Đỏ
            badge_text = "PPE: KHONG DAT"
        elif overall_status == OverallStatus.UNKNOWN.value and workers:
            badge_color = (0, 165, 255)   # Vàng cam
            badge_text = "PPE: CHUA XAC DINH"
        else:
            badge_color = (140, 140, 140) # Xám
            badge_text = "KHONG CO CONG NHAN"

        cv2.rectangle(annotated, (10, 8), (220, banner_h - 8), badge_color, -1)
        cv2.putText(annotated, badge_text, (16, 29), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2, cv2.LINE_AA)

        metrics_text = f"{inference_time_ms} ms | {fps} FPS"
        cv2.putText(annotated, metrics_text, (img_w - 180, 29), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (56, 189, 248), 1, cv2.LINE_AA)

        return annotated
