"""
ArcFace face embedding (InsightFace buffalo_l — w600k_r50) chạy bằng ONNX Runtime.

Nguyên tắc:
    - CHỈ tạo embedding khi thật sự có trọng số ONNX nạp được. Không sinh vector giả.
    - Nếu thiếu weights hoặc thiếu onnxruntime: `available == False` và pipeline
      chuyển phiên quét sang WAITING_FOR_MODEL (không báo đăng ký thành công).
    - ArcFace chỉ nhận ảnh khuôn mặt 2D đã align 112x112. Không đưa lưới 3D vào model.

Căn chỉnh (alignment): dùng 5 điểm landmark (2 mắt, mũi, 2 khoé miệng) do
MediaPipe Face Landmarker cung cấp trong trình duyệt, ước lượng phép biến đổi
similarity về template chuẩn ArcFace 112x112 (chuẩn InsightFace).
"""

from __future__ import annotations

import logging
import os
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

from backend.app.config import settings

logger = logging.getLogger(__name__)

# Template 5 điểm chuẩn của ArcFace (112x112), thứ tự: mắt trái, mắt phải, mũi,
# khoé miệng trái, khoé miệng phải (theo ảnh, không theo chủ thể).
ARCFACE_112_TEMPLATE = np.array(
    [
        [38.2946, 51.6963],
        [73.5318, 51.5014],
        [56.0252, 71.7366],
        [41.5493, 92.3655],
        [70.7299, 92.2041],
    ],
    dtype=np.float32,
)

ARCFACE_INPUT_SIZE = 112


class ArcFaceUnavailable(RuntimeError):
    """Chưa có trọng số ArcFace hoặc thiếu runtime."""


class ArcFaceRecognizer:
    """Bọc ONNX Runtime cho model ArcFace; lazy-load và an toàn khi thiếu weights."""

    def __init__(
        self,
        model_dir: Optional[str] = None,
        model_file: Optional[str] = None,
        model_version: Optional[str] = None,
        embedding_dim: Optional[int] = None,
    ):
        self.model_dir = model_dir or settings.ARCFACE_MODEL_PATH
        self.model_file = model_file or settings.ARCFACE_MODEL_FILE
        self.model_version = model_version or settings.ARCFACE_MODEL_VERSION
        self.embedding_dim = embedding_dim or settings.ARCFACE_EMBEDDING_DIM

        self._session = None
        self._input_name: Optional[str] = None
        self._load_error: Optional[str] = None
        self._load_attempted = False

    # ── Trạng thái ────────────────────────────────────────────────
    @property
    def model_path(self) -> str:
        return os.path.join(self.model_dir, self.model_file)

    def load(self) -> bool:
        """Nạp model (idempotent). Trả về True nếu sẵn sàng suy luận."""
        if self._load_attempted:
            return self._session is not None
        self._load_attempted = True

        if not os.path.isfile(self.model_path):
            self._load_error = (
                f"Không tìm thấy trọng số ArcFace tại '{self.model_path}'. "
                "Đặt file ONNX (InsightFace buffalo_l w600k_r50) vào thư mục models/arcface/."
            )
            logger.warning("[ArcFace] %s", self._load_error)
            return False

        try:
            import onnxruntime as ort  # noqa: WPS433
        except Exception as exc:  # pragma: no cover - phụ thuộc môi trường
            self._load_error = f"Thiếu onnxruntime: {exc}"
            logger.warning("[ArcFace] %s", self._load_error)
            return False

        try:
            opts = ort.SessionOptions()
            opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
            opts.intra_op_num_threads = max(1, min(4, (os.cpu_count() or 2)))
            self._session = ort.InferenceSession(
                self.model_path,
                sess_options=opts,
                providers=["CPUExecutionProvider"],
            )
            self._input_name = self._session.get_inputs()[0].name
            out_shape = self._session.get_outputs()[0].shape
            if isinstance(out_shape, (list, tuple)) and len(out_shape) == 2 and isinstance(out_shape[1], int):
                self.embedding_dim = int(out_shape[1])
            logger.info(
                "[ArcFace] Đã nạp model '%s' (dim=%s, version=%s)",
                self.model_path,
                self.embedding_dim,
                self.model_version,
            )
            return True
        except Exception as exc:
            self._session = None
            self._load_error = f"Không nạp được model ArcFace: {exc}"
            logger.error("[ArcFace] %s", self._load_error)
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
            "model_name": "ArcFace",
            "model_version": self.model_version if ok else None,
            "model_path": self.model_path,
            "embedding_dim": self.embedding_dim if ok else None,
            "runtime": "onnxruntime",
            "error": None if ok else self._load_error,
        }

    # ── Tiền xử lý / alignment ───────────────────────────────────
    @staticmethod
    def align(image_bgr: np.ndarray, keypoints5: Any) -> Optional[np.ndarray]:
        """Căn chỉnh khuôn mặt về 112x112 bằng 5 điểm landmark."""
        if image_bgr is None or image_bgr.size == 0:
            return None
        pts = np.asarray(keypoints5, dtype=np.float32)
        if pts.shape != (5, 2):
            return None
        if not np.all(np.isfinite(pts)):
            return None
        try:
            matrix, _ = cv2.estimateAffinePartial2D(
                pts, ARCFACE_112_TEMPLATE, method=cv2.LMEDS
            )
        except cv2.error:
            return None
        if matrix is None:
            return None
        aligned = cv2.warpAffine(
            image_bgr,
            matrix,
            (ARCFACE_INPUT_SIZE, ARCFACE_INPUT_SIZE),
            borderValue=0.0,
        )
        return aligned

    @staticmethod
    def preprocess(aligned_bgr: np.ndarray) -> np.ndarray:
        img = cv2.cvtColor(aligned_bgr, cv2.COLOR_BGR2RGB).astype(np.float32)
        img = (img - 127.5) / 127.5
        img = np.transpose(img, (2, 0, 1))  # CHW
        return np.expand_dims(img, axis=0)

    @staticmethod
    def aligned_sharpness(aligned_bgr: np.ndarray) -> float:
        gray = cv2.cvtColor(aligned_bgr, cv2.COLOR_BGR2GRAY)
        return float(cv2.Laplacian(gray, cv2.CV_64F).var())

    # ── Suy luận ─────────────────────────────────────────────────
    def embed_aligned(self, aligned_bgr: np.ndarray) -> np.ndarray:
        """Trả về vector embedding đã chuẩn hoá L2 (dim=512)."""
        if not self.load() or self._session is None:
            raise ArcFaceUnavailable(self._load_error or "ArcFace chưa sẵn sàng.")
        blob = self.preprocess(aligned_bgr)
        outputs = self._session.run(None, {self._input_name: blob})
        emb = np.asarray(outputs[0], dtype=np.float32).reshape(-1)
        norm = float(np.linalg.norm(emb))
        if norm < 1e-9:
            raise ArcFaceUnavailable("Model ArcFace trả về vector rỗng.")
        return emb / norm

    def embed_frame(
        self, image_bgr: np.ndarray, keypoints5: Any
    ) -> Tuple[np.ndarray, np.ndarray, float]:
        """
        Align + embedding từ một frame.

        Returns:
            (embedding L2-normalised, ảnh align 112x112, sharpness của ảnh align)
        """
        aligned = self.align(image_bgr, keypoints5)
        if aligned is None:
            raise ArcFaceUnavailable("Không căn chỉnh được khuôn mặt từ 5 điểm landmark.")
        sharpness = self.aligned_sharpness(aligned)
        return self.embed_aligned(aligned), aligned, sharpness

    # ── Kiểm tra tính hợp lệ của embedding ───────────────────────
    def is_valid_embedding(self, embedding: Any) -> Tuple[bool, str]:
        """
        Chặn embedding rỗng / sai số chiều / NaN / chưa chuẩn hoá trước khi ghi DB.
        Trả về (hợp_lệ, lý_do).
        """
        try:
            vec = np.asarray(embedding, dtype=np.float64).reshape(-1)
        except (TypeError, ValueError):
            return False, "Embedding không phải dãy số."
        if vec.size != self.embedding_dim:
            return False, f"Embedding sai số chiều ({vec.size} != {self.embedding_dim})."
        if not np.all(np.isfinite(vec)):
            return False, "Embedding chứa giá trị NaN/Inf."
        norm = float(np.linalg.norm(vec))
        if norm < 0.5:
            return False, "Embedding có chuẩn quá nhỏ (không hợp lệ)."
        if abs(norm - 1.0) > 1e-2:
            return False, "Embedding chưa được chuẩn hoá L2."
        return True, ""

    @staticmethod
    def cosine_similarity(a: Any, b: Any) -> float:
        """Cosine similarity của hai embedding (đã hoặc chưa chuẩn hoá L2)."""
        va = np.asarray(a, dtype=np.float32).reshape(-1)
        vb = np.asarray(b, dtype=np.float32).reshape(-1)
        na, nb = float(np.linalg.norm(va)), float(np.linalg.norm(vb))
        if na < 1e-9 or nb < 1e-9:
            return 0.0
        return float(np.dot(va, vb) / (na * nb))

    def best_match(
        self, embedding: Any, gallery: List[Dict[str, Any]], threshold: float
    ) -> Dict[str, Any]:
        """
        So khớp 1:N với gallery [{'worker_id', 'worker_code', 'embedding'}].
        Trả về kết quả tốt nhất + cờ `matched` theo ngưỡng cosine.
        """
        best_sim = -1.0
        best: Optional[Dict[str, Any]] = None
        for item in gallery:
            sim = self.cosine_similarity(embedding, item.get("embedding"))
            if sim > best_sim:
                best_sim = sim
                best = item
        matched = bool(best and best_sim >= threshold)
        return {
            "matched": matched,
            "similarity": best_sim if best else 0.0,
            "worker_id": best.get("worker_id") if best else None,
            "worker_code": best.get("worker_code") if best else None,
            "threshold": threshold,
        }


arcface_recognizer = ArcFaceRecognizer()
