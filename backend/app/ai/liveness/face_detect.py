"""
Phát hiện khuôn mặt cho luồng Kiosk (Liveness + ArcFace).

Dùng YuNet (OpenCV Zoo, MIT) chạy qua `cv2.FaceDetectorYN` — OpenCV DNN, CPU.
Model: models/facefactory/face_detection_yunet_2023mar.onnx (SHA256 ghi trong model_source.json).

Nguyên tắc:
    - Không có model -> trả `available == False`. KHÔNG fallback "cả ảnh là khuôn mặt",
      vì fallback như vậy sẽ khiến Liveness chạy trên ảnh không có mặt và cho kết quả sai.
    - Chỉ trả bbox của khuôn mặt lớn nhất (kiosk: 1 người/khung hình) + 5 landmark
      theo đúng thứ tự ArcFace cần: mắt trái ảnh, mắt phải ảnh, mũi, khoé miệng trái ảnh, khoé miệng phải ảnh.
      YuNet trả đúng thứ tự theo tọa độ ảnh (mắt phải chủ thể = trái ảnh, mắt trái chủ thể = phải ảnh,
      mũi, khoé miệng phải chủ thể = trái ảnh, khoé miệng trái chủ thể = phải ảnh) → giữ nguyên thứ tự [0, 1, 2, 3, 4].
    - Không ghi log toạ độ landmark (dữ liệu sinh trắc).
"""

from __future__ import annotations

import logging
import os
from typing import Any, Dict, Optional, Tuple

import cv2
import numpy as np

logger = logging.getLogger(__name__)

DEFAULT_DETECTOR_PATH = os.path.join("models", "facefactory", "face_detection_yunet_2023mar.onnx")
DEFAULT_SCORE_THRESHOLD = 0.6
DEFAULT_NMS_THRESHOLD = 0.3
# YuNet landmark order đã trùng với ArcFace/InsightFace 5-point order (theo ảnh: trái -> phải)
_YUNET_TO_ARCFACE_IDX = [0, 1, 2, 3, 4]


class FaceDetectorUnavailable(RuntimeError):
    """Không nạp được model phát hiện khuôn mặt."""


class FaceDetector:
    """YuNet face detector (bbox + 5 điểm landmark), lazy-load."""

    def __init__(
        self,
        model_path: Optional[str] = None,
        score_threshold: float = DEFAULT_SCORE_THRESHOLD,
        nms_threshold: float = DEFAULT_NMS_THRESHOLD,
        input_size: Tuple[int, int] = (320, 240),
    ):
        self.model_path = model_path or DEFAULT_DETECTOR_PATH
        self.score_threshold = float(score_threshold)
        self.nms_threshold = float(nms_threshold)
        self.input_size = input_size  # (w, h) — sẽ cập nhật theo kích thước frame thật
        self._detector = None
        self._load_attempted = False
        self._load_error: Optional[str] = None

    # ── Load ─────────────────────────────────────────────────────────
    def load(self) -> bool:
        if self._load_attempted:
            return self._detector is not None
        self._load_attempted = True

        if not os.path.isfile(self.model_path):
            self._load_error = (
                f"Không tìm thấy model phát hiện khuôn mặt tại '{self.model_path}'. "
                "Xem models/facefactory/model_source.json để tải lại."
            )
            logger.warning("[FaceDetector] %s", self._load_error)
            return False
        if not hasattr(cv2, "FaceDetectorYN"):
            self._load_error = "OpenCV hiện tại không có cv2.FaceDetectorYN."
            logger.warning("[FaceDetector] %s", self._load_error)
            return False

        try:
            self._detector = cv2.FaceDetectorYN.create(
                self.model_path, "", self.input_size,
                self.score_threshold, self.nms_threshold, 5000,
            )
            logger.info("[FaceDetector] Đã nạp '%s'", self.model_path)
            return True
        except Exception as exc:
            self._detector = None
            self._load_error = f"Không nạp được YuNet: {exc}"
            logger.error("[FaceDetector] %s", self._load_error)
            return False

    @property
    def available(self) -> bool:
        return self.load()

    @property
    def load_error(self) -> Optional[str]:
        return self._load_error

    def info(self) -> Dict[str, Any]:
        ok = self.load()
        return {
            "available": ok,
            "model_name": "YuNet face_detection_yunet_2023mar",
            "model_path": self.model_path,
            "runtime": "opencv-dnn/cpu",
            "score_threshold": self.score_threshold,
            "error": None if ok else self._load_error,
        }

    # ── Detect ───────────────────────────────────────────────────────
    def detect(self, image_bgr: np.ndarray) -> Optional[Dict[str, Any]]:
        """
        Phát hiện khuôn mặt lớn nhất và trả 5 landmark theo thứ tự ArcFace.

        Returns:
            {"bbox": [x, y, w, h], "score": float, "keypoints5": [[x,y]x5]}
            hoặc None nếu không có khuôn mặt / ảnh rỗng.

        Raises:
            FaceDetectorUnavailable: model chưa sẵn sàng.
        """
        if not self.load() or self._detector is None:
            raise FaceDetectorUnavailable(self._load_error or "Face detector chưa sẵn sàng.")
        if image_bgr is None or not isinstance(image_bgr, np.ndarray) or image_bgr.size == 0:
            return None
        if image_bgr.ndim != 3 or image_bgr.shape[2] != 3:
            return None

        h, w = image_bgr.shape[:2]
        if w < 24 or h < 24:
            return None

        self._detector.setInputSize((w, h))
        try:
            _, faces = self._detector.detect(image_bgr)
        except Exception as exc:  # pragma: no cover - phụ thuộc OpenCV
            logger.error("[FaceDetector] Lỗi detect: %s", exc)
            raise FaceDetectorUnavailable(f"Lỗi phát hiện khuôn mặt: {exc}") from exc

        if faces is None or len(faces) == 0:
            return None

        faces = np.asarray(faces, dtype=np.float32)
        # Cột cuối cùng là score; chọn khuôn mặt có diện tích lớn nhất trong số đạt ngưỡng
        best = None
        best_area = -1.0
        for row in faces:
            score = float(row[-1])
            if score < self.score_threshold:
                continue
            bw, bh = float(row[2]), float(row[3])
            if bw <= 1 or bh <= 1:
                continue
            area = bw * bh
            if area > best_area:
                best_area = area
                best = row
        if best is None:
            return None

        x, y, bw, bh = (float(v) for v in best[0:4])
        lm = best[4:14].reshape(5, 2)
        kp = [[float(v) for v in lm[i]] for i in _YUNET_TO_ARCFACE_IDX]

        return {
            "bbox": [x, y, bw, bh],
            "score": float(best[-1]),
            "keypoints5": kp,
        }


face_detector = FaceDetector()
