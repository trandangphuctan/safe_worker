"""
Liveness Service — Face Anti-Spoofing (MiniFASNetV2) cho Kiosk.

Trạng thái trả về (đúng 5 giá trị):
    LIVE        Khuôn mặt thật, xác suất >= LIVENESS_THRESHOLD.
    SPOOF       Khuôn mặt giả mạo, xác suất <  ngưỡng.
    UNCERTAIN   Không kết luận được: không xác minh được thứ tự lớp output,
                không phát hiện khuôn mặt, nhiều frame mâu thuẫn, hoặc model lỗi nhẹ.
    ERROR       Lỗi suy luận ONNX Runtime / ảnh không giải mã được.
    UNAVAILABLE Module tắt (DISABLED), thiếu weights, thiếu runtime, hoặc thiếu
                model phát hiện khuôn mặt.

Nguyên tắc bảo mật / an toàn:
    - KHÔNG giả lập điểm liveness. Không có model -> UNAVAILABLE, không bịa số.
    - KHÔNG dùng ngưỡng mặc định đóng vai trò "đạt chuẩn": ngưỡng lấy đúng từ
      .env, không clamp, và mặc định `LIVENESS_REQUIRE_ON_ATTENDANCE=false`.
    - Không ghi log vector khuôn mặt. Không log/không lưu ảnh webcam.
    - Kết quả chỉ chứa: status, score (1 số), reason_code, latency, model_version.
"""

from __future__ import annotations

import logging
import os
import statistics
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import numpy as np

from backend.app.ai.liveness.face_detect import FaceDetectorUnavailable, face_detector
from backend.app.ai.liveness.minifasnet import (
    LivenessModelError,
    LivenessModelUnavailable,
    MiniFASNetV2,
)
from backend.app.ai.liveness.preprocessing import PreprocessError
from backend.app.config import settings

logger = logging.getLogger(__name__)

# ── Trạng thái ──────────────────────────────────────────────────────────
STATUS_LIVE = "LIVE"
STATUS_SPOOF = "SPOOF"
STATUS_UNCERTAIN = "UNCERTAIN"
STATUS_ERROR = "ERROR"
STATUS_UNAVAILABLE = "UNAVAILABLE"
STATUS_DISABLED = "DISABLED"  # nội bộ: module tắt -> kiosk không bắt buộc liveness

ALL_STATUSES = (
    STATUS_LIVE, STATUS_SPOOF, STATUS_UNCERTAIN, STATUS_ERROR, STATUS_UNAVAILABLE,
)

# ── Thông báo tiếng Việt cho công nhân (không lộ chi tiết kỹ thuật) ─────
CONSUMER_MESSAGES: Dict[str, str] = {
    STATUS_LIVE: "Khuôn mặt hợp lệ.",
    STATUS_SPOOF: "Không thể xác minh khuôn mặt. Vui lòng nhìn trực tiếp vào camera, không dùng ảnh hoặc màn hình.",
    STATUS_UNCERTAIN: "Không thể xác minh khuôn mặt. Vui lòng giữ khuôn mặt trong khung hình và thử lại.",
    STATUS_ERROR: "Không thể xác minh khuôn mặt. Vui lòng thử lại sau ít phút.",
    STATUS_UNAVAILABLE: "Model Liveness chưa sẵn sàng. Vui lòng liên hệ bộ phận quản trị.",
    STATUS_DISABLED: "Chưa bật kiểm tra khuôn mặt.",
}

# ── Mã lý do kỹ thuật (dành cho log / ADMIN) ────────────────────────────
REASON_OK = "OK"
REASON_MODEL_DISABLED = "LIVENESS_DISABLED"
REASON_MODEL_MISSING = "MODEL_NOT_FOUND"
REASON_MODEL_LOAD_FAILED = "MODEL_LOAD_FAILED"
REASON_RUNTIME_MISSING = "RUNTIME_MISSING"
REASON_DETECTOR_UNAVAILABLE = "FACE_DETECTOR_UNAVAILABLE"
REASON_NO_FACE = "NO_FACE_DETECTED"
REASON_INVALID_IMAGE = "INVALID_IMAGE"
REASON_LABEL_ORDER_UNVERIFIED = "LABEL_ORDER_UNVERIFIED"
REASON_BELOW_THRESHOLD = "PROBABILITY_BELOW_THRESHOLD"
REASON_INFERENCE_ERROR = "INFERENCE_ERROR"
REASON_INCONSISTENT = "INCONSISTENT_FRAMES"


@dataclass
class LivenessResult:
    """Kết quả kiểm tra liveness. Không chứa dữ liệu sinh trắc."""

    status: str
    score: Optional[float] = None
    threshold: float = 0.0
    reason_code: str = ""
    message: str = ""
    latency_ms: float = 0.0
    model_version: Optional[str] = None
    frames_checked: int = 0
    face_bbox: Optional[List[float]] = None
    keypoints5: Optional[List[List[float]]] = field(default=None, repr=False)
    required: bool = False
    details: Dict[str, Any] = field(default_factory=dict, repr=False)

    @property
    def passed(self) -> bool:
        return self.status == STATUS_LIVE

    @property
    def blocks_attendance(self) -> bool:
        """
        Chỉ chặn chấm công khi được cấu hình bắt buộc và trạng thái không phải LIVE.
        """
        return bool(self.required) and self.status != STATUS_LIVE

    def to_public_dict(self) -> Dict[str, Any]:
        """Payload an toàn cho phản hồi API/kiosk (không kèm landmark)."""
        return {
            "status": self.status,
            "passed": self.passed,
            "score": None if self.score is None else round(float(self.score), 4),
            "threshold": round(float(self.threshold), 4),
            "reason_code": self.reason_code,
            "message": self.message,
            "latency_ms": round(float(self.latency_ms), 2),
            "model_version": self.model_version,
            "frames_checked": int(self.frames_checked),
        }


class LivenessService:
    """Facade dùng chung cho Kiosk. Singleton qua `liveness_service`."""

    def __init__(
        self,
        model: Optional[MiniFASNetV2] = None,
        detector=None,
        enabled: Optional[bool] = None,
        threshold: Optional[float] = None,
        require_on_attendance: Optional[bool] = None,
        model_path: Optional[str] = None,
    ):
        self._enabled_override = enabled
        self._threshold_override = threshold
        self._require_override = require_on_attendance
        self._model = model
        self._detector = detector
        self._model_path = model_path
        # Bộ nhớ đệm kết quả trong tiến trình: (mtime, size, info)
        self._info_cache: Optional[Dict[str, Any]] = None
        self._info_cache_key: Optional[tuple] = None

    # ── Cấu hình (đọc tươi từ settings mỗi lần để test patch được) ────
    @property
    def enabled(self) -> bool:
        if self._enabled_override is not None:
            return bool(self._enabled_override)
        return bool(getattr(settings, "LIVENESS_ENABLED", False))

    @property
    def required(self) -> bool:
        if self._require_override is not None:
            return bool(self._require_override)
        return bool(getattr(settings, "LIVENESS_REQUIRE_ON_ATTENDANCE", False))

    @property
    def threshold(self) -> float:
        if self._threshold_override is not None:
            return float(self._threshold_override)
        return float(getattr(settings, "LIVENESS_THRESHOLD", 0.5))

    @property
    def model_path(self) -> str:
        return self._model_path or getattr(settings, "LIVENESS_MODEL_PATH", "models/minifasnet/MiniFASNetV2.onnx")

    def _parse_label_order(self) -> Optional[List[str]]:
        raw = str(getattr(settings, "LIVENESS_LABEL_ORDER", "") or "")
        parts = [p.strip() for p in raw.replace(";", ",").split(",") if p.strip()]
        return parts or None

    def _parse_expected_shape(self) -> Optional[List[int]]:
        raw = str(getattr(settings, "LIVENESS_EXPECTED_OUTPUT_SHAPE", "") or "").strip()
        if not raw:
            return None
        try:
            return [int(x) for x in raw.lower().replace("x", ",").replace(" ", ",").split(",") if x.strip()]
        except ValueError:
            logger.warning("[Liveness] LIVENESS_EXPECTED_OUTPUT_SHAPE không hợp lệ: %r", raw)
            return None

    def _ensure_model(self) -> MiniFASNetV2:
        if self._model is None:
            self._model = MiniFASNetV2(
                model_path=self.model_path,
                model_type=getattr(settings, "LIVENESS_MODEL_TYPE", "minifasnet_v2"),
                crop_scale=float(getattr(settings, "LIVENESS_CROP_SCALE", 2.7)),
                input_size=int(getattr(settings, "LIVENESS_INPUT_SIZE", 80)),
                label_order=self._parse_label_order(),
                expected_output_shape=self._parse_expected_shape(),
            )
        return self._model

    def _ensure_detector(self):
        if self._detector is None:
            # face_detector singleton đã cấu hình từ settings khi import
            self._detector = face_detector
        return self._detector

    # ── Trạng thái ───────────────────────────────────────────────────
    @property
    def is_available(self) -> bool:
        if not self.enabled:
            return False
        return self._ensure_model().available

    def _unavailable_reason(self) -> tuple[str, str]:
        """Phân loại lý do không khả dụng -> (reason_code, chi tiết kỹ thuật)."""
        model = self._ensure_model()
        err = model.load_error or ""
        if "Không tìm thấy trọng số" in err:
            return REASON_MODEL_MISSING, err
        if "onnxruntime" in err.lower():
            return REASON_RUNTIME_MISSING, err
        return REASON_MODEL_LOAD_FAILED, err or "Model Liveness không khả dụng."

    def _detector_info(self) -> Optional[Dict[str, Any]]:
        """Chỉ đọc thông tin detector nếu detector đã được nạp hoặc đã tiêm sẵn."""
        det = self._detector
        if det is None:
            return None
        try:
            return det.info()
        except Exception:  # pragma: no cover
            return None

    def info(self, refresh: bool = False) -> Dict[str, Any]:
        """Thông tin model (ADMIN). Có cache theo mtime/size của file ONNX."""
        if not self.enabled:
            return {
                "enabled": False,
                "available": False,
                "status": STATUS_UNAVAILABLE,
                "reason_code": REASON_MODEL_DISABLED,
                "threshold": self.threshold,
                "required_on_attendance": self.required,
            }

        path = self.model_path
        try:
            st = os.stat(path)
            cache_key = (st.st_mtime_ns, st.st_size)
        except OSError:
            cache_key = (None, None)

        if refresh or self._info_cache is None or self._info_cache_key != cache_key:
            model = self._ensure_model()
            m = model.info()
            self._info_cache = {
                "enabled": True,
                "available": bool(m["available"]),
                "model": m,
                "detector": self._detector_info(),
                "threshold": self.threshold,
                "required_on_attendance": self.required,
                "status": STATUS_LIVE if m["available"] else STATUS_UNAVAILABLE,
                "reason_code": REASON_OK if m["available"] else self._unavailable_reason()[0],
                "label_order_verified": bool(m.get("label_order_verified")),
            }
            self._info_cache_key = cache_key
        return self._info_cache

    # ── Kiểm tra ─────────────────────────────────────────────────────
    def _result(
        self,
        status: str,
        *,
        reason_code: str,
        score: Optional[float] = None,
        latency_ms: float = 0.0,
        model_version: Optional[str] = None,
        frames_checked: int = 0,
        face_bbox: Optional[List[float]] = None,
        keypoints5: Optional[List[List[float]]] = None,
        details: Optional[Dict[str, Any]] = None,
    ) -> LivenessResult:
        return LivenessResult(
            status=status,
            score=score,
            threshold=self.threshold,
            reason_code=reason_code,
            message=CONSUMER_MESSAGES.get(status, "Không thể xác minh khuôn mặt."),
            latency_ms=latency_ms,
            model_version=model_version,
            frames_checked=frames_checked,
            face_bbox=face_bbox,
            keypoints5=keypoints5,
            required=self.required,
            details=details or {},
        )

    def check_image(
        self,
        image_bgr: np.ndarray,
        bbox: Optional[List[float]] = None,
        keypoints5: Optional[List[List[float]]] = None,
    ) -> LivenessResult:
        """
        Kiểm tra liveness cho một ảnh BGR.

        Args:
            image_bgr: Ảnh BGR (OpenCV).
            bbox:       [x, y, w, h] nếu đã phát hiện khuôn mặt ở tầng trên.
            keypoints5: 5 điểm landmark (tuỳ chọn) — không bắt buộc cho MiniFASNet.

        Returns:
            LivenessResult
        """
        t_start = time.perf_counter()

        if not self.enabled:
            return self._result(STATUS_DISABLED, reason_code=REASON_MODEL_DISABLED,
                                latency_ms=(time.perf_counter() - t_start) * 1000)

        if image_bgr is None or not isinstance(image_bgr, np.ndarray) or image_bgr.size == 0:
            return self._result(
                STATUS_ERROR, reason_code=REASON_INVALID_IMAGE,
                latency_ms=(time.perf_counter() - t_start) * 1000,
            )

        model = self._ensure_model()
        if not model.available:
            reason, _detail = self._unavailable_reason()
            return self._result(
                STATUS_UNAVAILABLE, reason_code=reason,
                latency_ms=(time.perf_counter() - t_start) * 1000,
            )

        model_version = model.model_version

        # 1) Xác định bbox khuôn mặt
        if bbox is None:
            try:
                det = self._ensure_detector().detect(image_bgr)
            except FaceDetectorUnavailable:
                return self._result(
                    STATUS_UNAVAILABLE, reason_code=REASON_DETECTOR_UNAVAILABLE,
                    latency_ms=(time.perf_counter() - t_start) * 1000,
                    model_version=model_version,
                )
            if det is None:
                return self._result(
                    STATUS_UNCERTAIN, reason_code=REASON_NO_FACE,
                    latency_ms=(time.perf_counter() - t_start) * 1000,
                    model_version=model_version,
                )
            bbox = det["bbox"]
            keypoints5 = keypoints5 or det.get("keypoints5")

        # 2) Nếu không xác minh được thứ tự lớp -> không kết luận
        if not model.label_order_verified or model.live_index is None:
            return self._result(
                STATUS_UNCERTAIN, reason_code=REASON_LABEL_ORDER_UNVERIFIED,
                latency_ms=(time.perf_counter() - t_start) * 1000,
                model_version=model_version,
                face_bbox=list(bbox), keypoints5=keypoints5,
                details={"load_error": model.load_error} if model.load_error else None,
            )

        # 3) Suy luận
        try:
            out = model.predict(image_bgr, bbox)
        except LivenessModelUnavailable:
            reason, _detail = self._unavailable_reason()
            return self._result(
                STATUS_UNAVAILABLE, reason_code=reason,
                latency_ms=(time.perf_counter() - t_start) * 1000,
                model_version=model_version,
            )
        except (LivenessModelError, PreprocessError) as exc:
            logger.warning("[Liveness] Lỗi suy luận: %s", exc)
            return self._result(
                STATUS_ERROR, reason_code=REASON_INFERENCE_ERROR,
                latency_ms=(time.perf_counter() - t_start) * 1000,
                model_version=model_version,
                face_bbox=list(bbox), keypoints5=keypoints5,
            )
        except Exception as exc:  # lỗi runtime không lường trước
            logger.error("[Liveness] Lỗi không xác định: %s", exc)
            return self._result(
                STATUS_ERROR, reason_code=REASON_INFERENCE_ERROR,
                latency_ms=(time.perf_counter() - t_start) * 1000,
                model_version=model_version,
            )

        live_index = model.live_index
        score = float(out["probs"][live_index])
        latency_ms = (time.perf_counter() - t_start) * 1000
        threshold = self.threshold

        if score >= threshold:
            return self._result(
                STATUS_LIVE, reason_code=REASON_OK, score=score,
                latency_ms=latency_ms, model_version=model_version,
                frames_checked=1, face_bbox=list(bbox), keypoints5=keypoints5,
            )
        return self._result(
            STATUS_SPOOF, reason_code=REASON_BELOW_THRESHOLD, score=score,
            latency_ms=latency_ms, model_version=model_version,
            frames_checked=1, face_bbox=list(bbox), keypoints5=keypoints5,
        )

    def check_frames(self, frames: List[Dict[str, Any]]) -> LivenessResult:
        """
        Kiểm tra trên nhiều frame. Mỗi frame: {"image": np.ndarray, "bbox": list|None}.

        Quy tắc tổng hợp (bảo thủ, không thiên vị "cho qua"):
            - Có frame UNAVAILABLE/ERROR và không có frame LIVE/SPOOF hợp lệ -> trả lỗi tương ứng.
            - Không có frame nào phát hiện khuôn mặt -> UNCERTAIN (NO_FACE_DETECTED).
            - Có >= 1 frame SPOOF -> SPOOF (một bằng chứng giả mạo là đủ để từ chối).
            - Tất cả frame hợp lệ đều LIVE -> LIVE với score = median.
            - Còn lại (LIVE lẫn UNCERTAIN, không có SPOOF) -> UNCERTAIN.
        """
        if not frames:
            return self._result(STATUS_ERROR, reason_code=REASON_INVALID_IMAGE)

        results = [self.check_image(f.get("image"), f.get("bbox")) for f in frames]
        evaluated = [r for r in results if r.status in (STATUS_LIVE, STATUS_SPOOF)]
        total_latency = sum(r.latency_ms for r in results)
        version = next((r.model_version for r in results if r.model_version), None)

        if not evaluated:
            # Ưu tiên báo lỗi hạ tầng nếu có
            for st in (STATUS_UNAVAILABLE, STATUS_ERROR, STATUS_UNCERTAIN):
                hit = next((r for r in results if r.status == st), None)
                if hit is not None:
                    return self._result(
                        st, reason_code=hit.reason_code, latency_ms=total_latency,
                        model_version=version, frames_checked=len(results),
                    )
            return self._result(
                STATUS_UNCERTAIN, reason_code=REASON_NO_FACE,
                latency_ms=total_latency, model_version=version, frames_checked=len(results),
            )

        spoofs = [r for r in evaluated if r.status == STATUS_SPOOF]
        lives = [r for r in evaluated if r.status == STATUS_LIVE]

        if spoofs:
            worst = min(spoofs, key=lambda r: r.score or 0.0)
            return self._result(
                STATUS_SPOOF, reason_code=REASON_BELOW_THRESHOLD, score=worst.score,
                latency_ms=total_latency, model_version=version,
                frames_checked=len(results), face_bbox=worst.face_bbox,
                keypoints5=worst.keypoints5,
                details={"spoof_frames": len(spoofs), "live_frames": len(lives)},
            )

        if len(lives) == len(results):
            scores = [r.score for r in lives if r.score is not None]
            median_score = float(statistics.median(scores)) if scores else None
            return self._result(
                STATUS_LIVE, reason_code=REASON_OK, score=median_score,
                latency_ms=total_latency, model_version=version,
                frames_checked=len(results), face_bbox=lives[0].face_bbox,
                keypoints5=lives[0].keypoints5,
                details={"live_frames": len(lives)},
            )

        # Có LIVE nhưng cũng có frame không kết luận -> không đủ bằng chứng
        scores = [r.score for r in lives if r.score is not None]
        return self._result(
            STATUS_UNCERTAIN, reason_code=REASON_INCONSISTENT,
            score=float(statistics.median(scores)) if scores else None,
            latency_ms=total_latency, model_version=version,
            frames_checked=len(results),
            details={"live_frames": len(lives), "total_frames": len(results)},
        )


# Singleton dùng chung trong app
liveness_service = LivenessService()
