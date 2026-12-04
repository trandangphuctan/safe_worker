"""
Tiền xử lý ảnh cho MiniFASNet (2.7_80x80).

QUAN TRỌNG: KHÔNG dùng preprocessing của ArcFace cho MiniFASNet.
    ArcFace: align 5 điểm -> 112x112 -> RGB -> (x-127.5)/127.5
    MiniFASNet: crop scale 2.7 quanh bbox -> 80x80 -> BGR -> [0,1] -> NCHW

Quy trình crop dưới đây là port 1:1 của `src/generate_patches.py::CropImage`
(Silent-Face-Anti-Spoofing, commit b6d5f04) — cùng công thức scale và cùng cách
dịch khung khi bbox chạm biên ảnh. Không dùng cách crop "tự chế" để tránh lệch
phân phối so với weights pretrained.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, Optional, Sequence, Tuple

import cv2
import numpy as np

logger = logging.getLogger(__name__)

DEFAULT_CROP_SCALE = 2.7
DEFAULT_INPUT_SIZE = 80


class PreprocessError(ValueError):
    """Ảnh hoặc bbox không hợp lệ để đưa vào MiniFASNet."""


# ── Crop ────────────────────────────────────────────────────────────────

def _get_new_box(
    src_w: int, src_h: int, bbox: Sequence[float], scale: float
) -> Tuple[int, int, int, int]:
    """Port 1:1 của CropImage._get_new_box (trả về left, top, right, bottom)."""
    x, y, box_w, box_h = float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3])
    if box_w <= 0 or box_h <= 0:
        raise PreprocessError("Kích thước khuôn mặt không hợp lệ (<= 0).")

    scale = min((src_h - 1) / box_h, min((src_w - 1) / box_w, float(scale)))
    new_width = box_w * scale
    new_height = box_h * scale
    center_x, center_y = box_w / 2 + x, box_h / 2 + y

    left_top_x = center_x - new_width / 2
    left_top_y = center_y - new_height / 2
    right_bottom_x = center_x + new_width / 2
    right_bottom_y = center_y + new_height / 2

    if left_top_x < 0:
        right_bottom_x -= left_top_x
        left_top_x = 0
    if left_top_y < 0:
        right_bottom_y -= left_top_y
        left_top_y = 0
    if right_bottom_x > src_w - 1:
        left_top_x -= right_bottom_x - src_w + 1
        right_bottom_x = src_w - 1
    if right_bottom_y > src_h - 1:
        left_top_y -= right_bottom_y - src_h + 1
        right_bottom_y = src_h - 1

    return int(left_top_x), int(left_top_y), int(right_bottom_x), int(right_bottom_y)


def crop_face(
    image_bgr: np.ndarray,
    bbox: Sequence[float],
    scale: float = DEFAULT_CROP_SCALE,
    out_w: int = DEFAULT_INPUT_SIZE,
    out_h: int = DEFAULT_INPUT_SIZE,
) -> np.ndarray:
    """
    Crop khuôn mặt theo bbox `[x, y, w, h]` với scale 2.7, resize về out_w x out_h.

    Returns:
        Ảnh BGR uint8 kích thước out_h x out_w.

    Raises:
        PreprocessError: ảnh rỗng / bbox sai / vùng crop rỗng.
    """
    if image_bgr is None or not isinstance(image_bgr, np.ndarray) or image_bgr.size == 0:
        raise PreprocessError("Ảnh đầu vào rỗng hoặc không phải ndarray.")
    if image_bgr.ndim != 3 or image_bgr.shape[2] != 3:
        raise PreprocessError(f"Ảnh phải có 3 kênh (nhận {image_bgr.shape}).")
    if not np.all(np.isfinite(np.asarray(bbox, dtype=np.float64))):
        raise PreprocessError("bbox chứa giá trị NaN/Inf.")
    if len(bbox) != 4:
        raise PreprocessError("bbox phải có 4 phần tử [x, y, w, h].")
    if scale <= 0:
        raise PreprocessError("scale phải > 0.")

    src_h, src_w = image_bgr.shape[:2]
    if src_w < 2 or src_h < 2:
        raise PreprocessError("Ảnh quá nhỏ để crop khuôn mặt.")

    l, t, r, b = _get_new_box(src_w, src_h, bbox, scale)
    if r <= l or b <= t:
        raise PreprocessError("Vùng crop khuôn mặt rỗng sau khi áp scale.")

    patch = image_bgr[t: b + 1, l: r + 1]
    if patch.size == 0:
        raise PreprocessError("Vùng crop khuôn mặt rỗng.")

    dst = cv2.resize(patch, (int(out_w), int(out_h)), interpolation=cv2.INTER_LINEAR)
    return dst


# ── Blob NCHW ───────────────────────────────────────────────────────────

def to_input_blob(patch_bgr: np.ndarray, input_size: int = DEFAULT_INPUT_SIZE) -> np.ndarray:
    """
    BGR uint8 patch -> float32 NCHW (1,3,H,W) trong [0,255].

    - Giữ nguyên thứ tự kênh BGR ở input ONNX: graph MiniFASNetV2.onnx đã đóng gói
      Conv 1x1 hoán vị BGR->RGB (xem models/minifasnet/model_source.json).
    - GIỮ NGUYÊN thang [0,255] — KHÔNG chia 255: to_tensor gốc của
      Silent-Face-Anti-Spoofing trả float [0,255] (không normalize), model được
      train trên phân phối đó. Chia 255 sẽ khiến mọi khuôn mặt thật bị nhận là
      fake (đã xác minh bằng test: [0,1] real=0.007 vs [0,255] real=0.99).
    - KHÔNG trừ mean, KHÔNG chia std (khác ArcFace).
    """
    if patch_bgr is None or patch_bgr.size == 0:
        raise PreprocessError("Patch khuôn mặt rỗng.")
    if patch_bgr.ndim != 3 or patch_bgr.shape[2] != 3:
        raise PreprocessError(f"Patch phải có 3 kênh (nhận {patch_bgr.shape}).")
    if patch_bgr.shape[0] != input_size or patch_bgr.shape[1] != input_size:
        patch_bgr = cv2.resize(patch_bgr, (input_size, input_size), interpolation=cv2.INTER_LINEAR)

    # QUAN TRỌNG: giữ [0,255], KHÔNG chia 255 (model train trên to_tensor [0,255])
    arr = patch_bgr.astype(np.float32)
    blob = np.transpose(arr, (2, 0, 1))  # HWC -> CHW, giữ BGR
    blob = np.expand_dims(blob, axis=0)  # NCHW
    return np.ascontiguousarray(blob, dtype=np.float32)


# ── Tổng hợp ────────────────────────────────────────────────────────────

def prepare_patch_and_blob(
    image_bgr: np.ndarray,
    bbox: Sequence[float],
    scale: float = DEFAULT_CROP_SCALE,
    input_size: int = DEFAULT_INPUT_SIZE,
) -> Tuple[np.ndarray, np.ndarray]:
    """Trả về (patch BGR uint8 80x80, blob float32 NCHW) đã kiểm tra hợp lệ."""
    patch = crop_face(image_bgr, bbox, scale=scale, out_w=input_size, out_h=input_size)
    blob = to_input_blob(patch, input_size=input_size)
    return patch, blob


def describe_preprocessing(scale: float, input_size: int) -> Dict[str, Any]:
    """Mô tả cấu hình tiền xử lý (dùng cho log/kiểm thử, không chứa dữ liệu sinh trắc)."""
    return {
        "crop_scale": float(scale),
        "input_size": int(input_size),
        "channel_order": "BGR",
        "pixel_range": "[0,255]",
        "layout": "NCHW",
        "normalization": "none",
        "resize_interpolation": "INTER_LINEAR",
    }
