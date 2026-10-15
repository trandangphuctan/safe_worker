"""
YOLOv11 PPE Detection — helmet & safety vest.

Model: models/yolo/best.pt
Classes: {0: helmet, 1: no-helmet, 2: no-vest, 3: person, 4: vest}

Post-processing:
- Conflict resolution: nếu helmet + no-helmet overlap IoU > 0.3,
  chỉ giữ class có confidence cao hơn.
- Tương tự cho vest + no-vest.
- Confidence threshold: 0.55 (tránh false positive)
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Optional

import numpy as np

logger = logging.getLogger(__name__)

# ── Constants ──────────────────────────────────────────────
MODEL_PATH        = "models/yolo/best.pt"
CONF_THRESHOLD    = 0.55   # Tăng để giảm false positive
IOU_NMS_THRESHOLD = 0.45   # NMS IoU cho YOLO
CONFLICT_IOU      = 0.30   # Ngưỡng IoU để xác định 2 box "cùng vùng"

CLASS_HELMET    = 0
CLASS_NO_HELMET = 1
CLASS_NO_VEST   = 2
CLASS_PERSON    = 3
CLASS_VEST      = 4

# Cặp class xung đột — cùng vùng chỉ giữ 1
CONFLICT_PAIRS = [
    (CLASS_HELMET, CLASS_NO_HELMET),   # helmet vs no-helmet
    (CLASS_VEST,   CLASS_NO_VEST),     # vest vs no-vest
]


# ── Data classes ───────────────────────────────────────────
@dataclass
class Detection:
    cls_id: int
    label:  str
    conf:   float
    box:    list[float]   # [x1, y1, x2, y2]


@dataclass
class PPEResult:
    """Kết quả PPE check cho một lần chụp ảnh."""
    helmet_detected:  bool  = False
    vest_detected:    bool  = False
    person_detected:  bool  = False
    helmet_conf:      float = 0.0
    vest_conf:        float = 0.0
    detections:       list[Detection] = field(default_factory=list)

    @property
    def ppe_ok(self) -> bool:
        """Trả về True nếu có cả mũ bảo hộ lẫn áo phản quang."""
        return self.helmet_detected and self.vest_detected

    @property
    def compliance_label(self) -> str:
        if not self.person_detected:
            return "Không có công nhân"
        if self.ppe_ok:
            return "ĐẠT — Đủ bảo hộ"
        missing = []
        if not self.helmet_detected:
            missing.append("thiếu mũ bảo hộ")
        if not self.vest_detected:
            missing.append("thiếu áo phản quang")
        return "KHÔNG ĐẠT — " + ", ".join(missing)


# ── Helper: tính IoU giữa 2 bounding box ──────────────────
def _iou(b1: list[float], b2: list[float]) -> float:
    xi1 = max(b1[0], b2[0]); yi1 = max(b1[1], b2[1])
    xi2 = min(b1[2], b2[2]); yi2 = min(b1[3], b2[3])
    inter = max(0.0, xi2 - xi1) * max(0.0, yi2 - yi1)
    if inter == 0:
        return 0.0
    a1 = (b1[2] - b1[0]) * (b1[3] - b1[1])
    a2 = (b2[2] - b2[0]) * (b2[3] - b2[1])
    return inter / (a1 + a2 - inter + 1e-6)


# ── Post-processing: giải quyết conflict class ────────────
def _resolve_conflicts(dets: list[Detection]) -> list[Detection]:
    """
    Nếu 2 detection cùng vùng (IoU > CONFLICT_IOU) thuộc cặp class
    xung đột (helmet/no-helmet hoặc vest/no-vest), loại bỏ cái có
    confidence thấp hơn.
    """
    if len(dets) < 2:
        return dets

    keep = [True] * len(dets)

    for cls_a, cls_b in CONFLICT_PAIRS:
        for i, di in enumerate(dets):
            if not keep[i]:
                continue
            if di.cls_id not in (cls_a, cls_b):
                continue
            for j, dj in enumerate(dets):
                if i >= j or not keep[j]:
                    continue
                if dj.cls_id not in (cls_a, cls_b):
                    continue
                if di.cls_id == dj.cls_id:
                    continue  # cùng class, để NMS xử lý
                # 2 class xung đột — kiểm tra overlap
                overlap = _iou(di.box, dj.box)
                if overlap > CONFLICT_IOU:
                    # Bỏ cái confidence thấp hơn
                    if di.conf >= dj.conf:
                        keep[j] = False
                        logger.debug(
                            f"[PPE] Conflict resolved: giữ {di.label}({di.conf:.2f}), "
                            f"bỏ {dj.label}({dj.conf:.2f}), IoU={overlap:.2f}"
                        )
                    else:
                        keep[i] = False
                        logger.debug(
                            f"[PPE] Conflict resolved: giữ {dj.label}({dj.conf:.2f}), "
                            f"bỏ {di.label}({di.conf:.2f}), IoU={overlap:.2f}"
                        )
                        break  # di đã bị loại

    return [d for d, k in zip(dets, keep) if k]


# ── PPE Detector class ─────────────────────────────────────
class PPEDetector:
    """
    Singleton detector cho PPE check.
    Lazy-load model khi gọi lần đầu.
    """

    def __init__(self):
        self._model = None
        self._names: dict[int, str] = {}

    def _load(self) -> bool:
        """Load YOLO model. Trả về False nếu chưa có weights."""
        if self._model is not None:
            return True
        try:
            from ultralytics import YOLO  # noqa: PLC0415
            self._model = YOLO(MODEL_PATH)
            self._names = self._model.names
            logger.info(f"[PPE] Model loaded: {MODEL_PATH}, classes={self._names}")
            return True
        except FileNotFoundError:
            logger.warning(f"[PPE] Weights không tìm thấy: {MODEL_PATH}")
            return False
        except Exception as e:
            logger.error(f"[PPE] Load model thất bại: {e}")
            return False

    @property
    def is_available(self) -> bool:
        return self._load()

    def predict(
        self,
        image_bytes: bytes,
        conf: float = CONF_THRESHOLD,
        iou: float  = IOU_NMS_THRESHOLD,
    ) -> Optional[PPEResult]:
        """
        Chạy PPE detection trên ảnh.

        Args:
            image_bytes: Ảnh dạng bytes (JPEG/PNG).
            conf: Confidence threshold (default 0.55).
            iou:  NMS IoU threshold (default 0.45).

        Returns:
            PPEResult hoặc None nếu model chưa sẵn sàng.
        """
        if not self._load():
            return None

        # Decode ảnh
        try:
            import cv2  # noqa: PLC0415
            arr = np.frombuffer(image_bytes, dtype=np.uint8)
            img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            if img is None:
                logger.error("[PPE] Không decode được ảnh")
                return None
        except Exception as e:
            logger.error(f"[PPE] Lỗi decode ảnh: {e}")
            return None

        # Inference
        try:
            results = self._model.predict(
                img,
                conf=conf,
                iou=iou,
                verbose=False,
                device="cpu",
            )
        except Exception as e:
            logger.error(f"[PPE] Inference thất bại: {e}")
            return None

        # Parse raw detections
        raw: list[Detection] = []
        boxes = results[0].boxes
        if boxes is not None:
            for b in boxes:
                cls_id = int(b.cls[0])
                raw.append(Detection(
                    cls_id=cls_id,
                    label=self._names.get(cls_id, str(cls_id)),
                    conf=float(b.conf[0]),
                    box=b.xyxy[0].tolist(),
                ))

        # ── Post-processing: giải quyết conflict class ──
        dets = _resolve_conflicts(raw)

        logger.debug(
            f"[PPE] raw={len(raw)} dets, after conflict resolve={len(dets)}: "
            + ", ".join(f"{d.label}({d.conf:.2f})" for d in dets)
        )

        # ── Tổng hợp kết quả ──
        result = PPEResult(detections=dets)
        for d in dets:
            if d.cls_id == CLASS_HELMET:
                result.helmet_detected = True
                result.helmet_conf = max(result.helmet_conf, d.conf)
            elif d.cls_id == CLASS_VEST:
                result.vest_detected = True
                result.vest_conf = max(result.vest_conf, d.conf)
            elif d.cls_id == CLASS_PERSON:
                result.person_detected = True

        return result


# Singleton
ppe_detector = PPEDetector()
