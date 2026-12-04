"""
MiniFASNet (Silent-Face-Anti-Spoofing) — Liveness Detection chạy ONNX Runtime (CPU).

Nguyên tắc bắt buộc:
    - CHỈ trả kết quả khi thật sự có file ONNX nạp được và graph đã kiểm tra shape.
    - KHÔNG sinh điểm giả. Không có weights -> `available == False`, service trả UNAVAILABLE.
    - Thứ tự lớp output KHÔNG được mặc định là [live, spoof]:
        * model `2.7_80x80_MiniFASNetV2` có 3 lớp: [fake, real, fake] (verdict index 1).
        * Chỉ chấp nhận khi khớp whitelist bên dưới (đã đối chiếu source gốc) hoặc khi
          truyền tường minh `expected_output_shape` + `live_index` từ cấu hình đã xác minh.
        * Ngược lại -> `label_order_verified == False`, service trả UNCERTAIN.
    - Preprocessing là của MiniFASNet (crop 2.7 -> 80x80 -> BGR -> [0,1] -> NCHW),
      KHÔNG dùng preprocessing của ArcFace.
"""

from __future__ import annotations

import logging
import os
import time
from typing import Any, Dict, Optional, Sequence, Tuple

import numpy as np

from backend.app.ai.liveness.preprocessing import (
    DEFAULT_CROP_SCALE,
    DEFAULT_INPUT_SIZE,
    PreprocessError,
    crop_face,
    to_input_blob,
)

logger = logging.getLogger(__name__)

MODEL_TYPE_MINIFASNET_V2 = "minifasnet_v2"

# Whitelist thứ tự lớp cho các weights đã đối chiếu source gốc.
# Nguồn: minivision-ai/Silent-Face-Anti-Spoofing @ b6d5f04
#   - test.py:              `if label == 1: "Real Face" else: "Fake Face"`
#   - train_main.py:        CrossEntropyLoss, num_classes = 3
#   - 2.7_80x80...pth:      prob.weight shape (3, 128) -> 3 lớp
LABEL_ORDER_WHITELIST: Dict[str, Dict[str, Any]] = {
    MODEL_TYPE_MINIFASNET_V2: {
        "num_classes": 3,
        "labels": ["fake", "real", "fake"],
        "live_index": 1,
        "source": "Silent-Face-Anti-Spoofing@b6d5f04/test.py (label==1 -> Real Face)",
    },
}

# Shape kỳ vọng của graph đã export (models/minifasnet/model_source.json).
EXPECTED_INPUT_SHAPE = (1, 3, DEFAULT_INPUT_SIZE, DEFAULT_INPUT_SIZE)
ACCEPTED_OUTPUT_SHAPES = {(1, 2), (1, 3)}


class LivenessModelError(RuntimeError):
    """Lỗi khi suy luận bằng MiniFASNet (không phải trạng thái thiếu model)."""


class LivenessModelUnavailable(RuntimeError):
    """Chưa có trọng số hoặc thiếu ONNX Runtime."""


class MiniFASNetV2:
    """Bọc ONNX Runtime cho MiniFASNet; lazy-load và an toàn khi thiếu weights."""

    def __init__(
        self,
        model_path: str,
        model_type: str = MODEL_TYPE_MINIFASNET_V2,
        crop_scale: float = DEFAULT_CROP_SCALE,
        input_size: int = DEFAULT_INPUT_SIZE,
        label_order: Optional[Sequence[str]] = None,
        expected_output_shape: Optional[Sequence[int]] = None,
        model_version: Optional[str] = None,
    ):
        self.model_path = model_path
        self.model_type = (model_type or MODEL_TYPE_MINIFASNET_V2).strip().lower()
        self.crop_scale = float(crop_scale)
        self.input_size = int(input_size)
        self.model_version = model_version or self.model_type

        # Cấu hình thứ tự lớp (chỉ được coi là đã xác minh khi khớp bằng chứng).
        self._configured_labels = [str(x).strip().lower() for x in (label_order or []) if str(x).strip()]
        self._configured_out_shape = tuple(int(x) for x in expected_output_shape) if expected_output_shape else None

        self._session = None
        self._input_name: Optional[str] = None
        self._output_names: Optional[list] = None
        self._load_attempted = False
        self._load_error: Optional[str] = None

        self._input_shape: Optional[Tuple[int, ...]] = None
        self._output_shape: Optional[Tuple[int, ...]] = None
        self._labels: Optional[list] = None
        self._live_index: Optional[int] = None
        self._label_order_verified = False
        self._label_order_source: Optional[str] = None

    # ── Metadata ─────────────────────────────────────────────────────
    @property
    def model_filename(self) -> str:
        return os.path.basename(self.model_path)

    # ── Load ─────────────────────────────────────────────────────────
    def _resolve_label_order(self) -> None:
        """Xác định thứ tự lớp. Chỉ đánh dấu verified khi có bằng chứng khớp."""
        out_n = int(self._output_shape[-1]) if self._output_shape else 0

        # 1) Ưu tiên whitelist theo model_type (khớp shape đã export)
        entry = LABEL_ORDER_WHITELIST.get(self.model_type)
        if (
            entry
            and out_n == entry["num_classes"]
            and tuple(self._output_shape) in ACCEPTED_OUTPUT_SHAPES
            and tuple(self._input_shape) == EXPECTED_INPUT_SHAPE
        ):
            self._labels = list(entry["labels"])
            self._live_index = int(entry["live_index"])
            self._label_order_verified = True
            self._label_order_source = entry["source"]
            return

        # 2) Cấu hình tường minh từ .env (LIVENESS_LABEL_ORDER) khi đúng shape
        if self._configured_labels:
            if out_n != len(self._configured_labels):
                logger.warning(
                    "[MiniFASNet] LIVENESS_LABEL_ORDER có %d lớp nhưng output có %d lớp — bỏ qua.",
                    len(self._configured_labels), out_n,
                )
                return
            if "real" not in self._configured_labels and "live" not in self._configured_labels:
                logger.warning("[MiniFASNet] LIVENESS_LABEL_ORDER không có lớp real/live — bỏ qua.")
                return
            live_candidates = [
                i for i, v in enumerate(self._configured_labels) if v in ("real", "live")
            ]
            if len(live_candidates) != 1:
                logger.warning("[MiniFASNet] LIVENESS_LABEL_ORDER mơ hồ khi xác định lớp live — bỏ qua.")
                return
            if self._configured_out_shape and self._configured_out_shape != tuple(self._output_shape):
                logger.warning(
                    "[MiniFASNet] LIVENESS_EXPECTED_OUTPUT_SHAPE=%s không khớp graph %s — bỏ qua.",
                    self._configured_out_shape, tuple(self._output_shape),
                )
                return
            self._labels = list(self._configured_labels)
            self._live_index = int(live_candidates[0])
            self._label_order_verified = self._configured_out_shape is not None
            self._label_order_source = "LIVENESS_LABEL_ORDER (.env) + LIVENESS_EXPECTED_OUTPUT_SHAPE"
            if not self._label_order_verified:
                logger.warning(
                    "[MiniFASNet] Có LIVENESS_LABEL_ORDER nhưng chưa khai báo "
                    "LIVENESS_EXPECTED_OUTPUT_SHAPE -> không coi là đã xác minh."
                )
            return

        # 3) Không có bằng chứng
        self._labels = None
        self._live_index = None
        self._label_order_verified = False
        self._label_order_source = None

    def load(self) -> bool:
        """Nạp model (idempotent). True nếu sẵn sàng suy luận."""
        if self._load_attempted:
            return self._session is not None
        self._load_attempted = True

        if not os.path.isfile(self.model_path):
            self._load_error = (
                f"Không tìm thấy trọng số Liveness tại '{self.model_path}'. "
                "Xem models/minifasnet/README.md để tải model."
            )
            logger.warning("[MiniFASNet] %s", self._load_error)
            return False

        try:
            import onnxruntime as ort  # noqa: WPS433 (lazy import, phụ thuộc môi trường)
        except Exception as exc:  # pragma: no cover
            self._load_error = f"Thiếu onnxruntime: {exc}"
            logger.warning("[MiniFASNet] %s", self._load_error)
            return False

        try:
            opts = ort.SessionOptions()
            opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
            opts.intra_op_num_threads = max(1, min(2, (os.cpu_count() or 2)))
            self._session = ort.InferenceSession(
                self.model_path, sess_options=opts, providers=["CPUExecutionProvider"]
            )
            inp = self._session.get_inputs()[0]
            outs = self._session.get_outputs()
            if not outs:
                raise LivenessModelError("Graph ONNX không có output.")

            self._input_name = inp.name
            self._output_names = [o.name for o in outs]
            self._input_shape = tuple(inp.shape)
            self._output_shape = tuple(outs[0].shape)

            if self._input_shape != EXPECTED_INPUT_SHAPE:
                raise LivenessModelError(
                    f"Input shape không khớp: {self._input_shape} != {EXPECTED_INPUT_SHAPE}."
                )
            if len(self._output_shape) != 2 or self._output_shape[-1] not in (2, 3):
                raise LivenessModelError(
                    f"Output shape không hợp lệ cho bài toán phân loại: {self._output_shape}."
                )

            self._resolve_label_order()
            logger.info(
                "[MiniFASNet] Đã nạp '%s' in=%s out=%s labels=%s verified=%s",
                self.model_path, self._input_shape, self._output_shape,
                self._labels, self._label_order_verified,
            )
            return True
        except Exception as exc:
            self._session = None
            self._load_error = f"Không nạp được model Liveness: {exc}"
            logger.error("[MiniFASNet] %s", self._load_error)
            return False

    @property
    def available(self) -> bool:
        return self.load()

    @property
    def load_error(self) -> Optional[str]:
        return self._load_error

    @property
    def label_order_verified(self) -> bool:
        self.load()
        return self._label_order_verified

    @property
    def live_index(self) -> Optional[int]:
        self.load()
        return self._live_index

    def info(self) -> Dict[str, Any]:
        """Thông tin kỹ thuật (dành cho ADMIN/health check)."""
        ok = self.load()
        return {
            "available": ok,
            "model_name": "MiniFASNetV2",
            "model_type": self.model_type,
            "model_version": self.model_version,
            "model_path": self.model_path,
            "runtime": "onnxruntime",
            "provider": "CPUExecutionProvider",
            "input_shape": list(self._input_shape) if ok else None,
            "output_shape": list(self._output_shape) if ok else None,
            "labels": self._labels if ok else None,
            "live_index": self._live_index if ok else None,
            "label_order_verified": self._label_order_verified if ok else False,
            "label_order_source": self._label_order_source if ok else None,
            "crop_scale": self.crop_scale,
            "input_size": self.input_size,
            "preprocessing": "crop2.7->80x80 BGR[0,255]->NCHW",
            "error": None if ok else self._load_error,
        }

    # ── Suy luận ─────────────────────────────────────────────────────
    def predict_patch(self, patch_bgr: np.ndarray) -> Dict[str, Any]:
        """
        Chạy inference trên patch đã crop 80x80 (BGR uint8).

        Returns:
            {"probs": [...], "labels": [...], "live_index": int, "raw_shape": [...]}

        Raises:
            LivenessModelUnavailable: chưa có weights/runtime.
            LivenessModelError: lỗi suy luận hoặc output bất thường.
        """
        if not self.load() or self._session is None:
            raise LivenessModelUnavailable(self._load_error or "MiniFASNet chưa sẵn sàng.")

        blob = to_input_blob(patch_bgr, input_size=self.input_size)
        if blob.shape != self._input_shape:
            raise LivenessModelError(
                f"Blob {blob.shape} không khớp input graph {self._input_shape}."
            )

        try:
            outputs = self._session.run(self._output_names, {self._input_name: blob})
        except Exception as exc:
            raise LivenessModelError(f"ONNX Runtime lỗi khi suy luận: {exc}") from exc

        probs = np.asarray(outputs[0], dtype=np.float64)
        if probs.ndim == 2:
            probs = probs[0]
        probs = probs.reshape(-1)

        if probs.size not in (2, 3) or not np.all(np.isfinite(probs)):
            raise LivenessModelError(f"Output model bất thường: {outputs[0]!r}")
        if np.any(probs < -1e-6) or np.any(probs > 1 + 1e-6) or abs(float(probs.sum()) - 1.0) > 1e-3:
            raise LivenessModelError(
                f"Output không phải xác suất softmax (sum={float(probs.sum()):.4f})."
            )

        return {
            "probs": [float(p) for p in probs],
            "labels": list(self._labels) if self._labels else None,
            "live_index": self._live_index,
            "raw_shape": list(np.shape(outputs[0])),
        }

    def predict(self, image_bgr: np.ndarray, bbox: Sequence[float]) -> Dict[str, Any]:
        """Crop theo scale 2.7 rồi suy luận. Trả về kết quả kèm latency crop."""
        if not self.load() or self._session is None:
            raise LivenessModelUnavailable(self._load_error or "MiniFASNet chưa sẵn sàng.")
        t0 = time.perf_counter()
        try:
            patch = crop_face(
                image_bgr, bbox,
                scale=self.crop_scale,
                out_w=self.input_size, out_h=self.input_size,
            )
        except PreprocessError as exc:
            raise LivenessModelError(f"Tiền xử lý thất bại: {exc}") from exc
        result = self.predict_patch(patch)
        result["preprocess_ms"] = round((time.perf_counter() - t0) * 1000, 2)
        return result
