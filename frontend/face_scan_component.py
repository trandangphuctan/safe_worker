"""
Streamlit component: quét khuôn mặt 3D trực tiếp trên webcam.

Component chạy MediaPipe Face Landmarker (WASM, đóng gói cục bộ trong
`frontend/components/face_scan_3d/vendor/`) ngay trong trình duyệt:

    - Vẽ lưới 3D (tesselation 478 điểm) theo thời gian thực trên khuôn mặt.
    - Hướng dẫn công nhân xoay đầu FRONT -> LEFT -> RIGHT -> FINAL.
    - Tự động thu frame tốt nhất cho từng góc và gửi thẳng lên backend
      (`/api/workers/{id}/face-scan/...`) bằng token của HR đang đăng nhập.
    - Không lưu frame trong localStorage; dữ liệu chỉ nằm trong RAM của tab
      cho tới khi gửi lên backend.

Giá trị trả về cho Streamlit (khi hoàn tất) là dict:
    {"event": "scan_completed", "scan_id": ..., "registered": bool, ...}
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, Optional

import streamlit.components.v1 as components

_COMPONENT_DIR = Path(__file__).resolve().parent / "components" / "face_scan_3d"

_face_scan_component = components.declare_component(
    "safe_worker_face_scan_3d",
    path=str(_COMPONENT_DIR),
)


def render_face_scan_3d(
    token: str,
    worker_id: Optional[int],
    worker_code: str = "",
    worker_name: str = "",
    arcface_available: Optional[bool] = None,
    is_reregister: bool = False,
    api_base_url: Optional[str] = None,
    key: str = "face_scan_3d",
) -> Optional[Dict[str, Any]]:
    """
    Render trình quét khuôn mặt Face ID.

    Returns:
        Dict kết quả khi HR bấm "XÁC NHẬN VÀ LƯU" (event="scan_confirmed") hoặc
        "HỦY ĐĂNG KÝ" (event="scan_cancelled"), ngược lại None.
    """
    if api_base_url is None:
        api_base_url = os.getenv("API_BASE_URL", "http://127.0.0.1:8000/api")

    return _face_scan_component(
        token=token,
        api_base=api_base_url,
        worker_id=worker_id,
        worker_code=worker_code or "",
        worker_name=worker_name or "",
        arcface_available=arcface_available,
        is_reregister=bool(is_reregister),
        key=key,
        default=None,
    )
