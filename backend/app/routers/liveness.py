"""
Liveness Router — Trạng thái Face Anti-Spoofing cho Kiosk & ADMIN.

Hai endpoint:
    GET /api/liveness/status       Trạng thái đơn giản cho Kiosk (không cần đăng nhập,
                                   không lộ thông số kỹ thuật AI).
    GET /api/liveness/model-info   Chỉ ADMIN: chi tiết model (shape, label order,
                                   version, đường dẫn, lỗi nạp model).
"""

from __future__ import annotations

import logging
from typing import Any, Dict

from fastapi import APIRouter, Depends

from backend.app.config import settings
from backend.app.models.admin import Admin
from backend.app.services.auth_service import require_admin
from backend.app.services.liveness_service import (
    CONSUMER_MESSAGES,
    STATUS_DISABLED,
    STATUS_UNAVAILABLE,
    liveness_service,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/liveness", tags=["Liveness (Anti-Spoofing)"])


@router.get("/status", summary="Trạng thái kiểm tra khuôn mặt (cho Kiosk)")
def liveness_status() -> Dict[str, Any]:
    """
    Trả về trạng thái đơn giản để Kiosk hiển thị cho công nhân.
    Không trả điểm số, không trả đường dẫn model hay chi tiết lỗi kỹ thuật.
    """
    enabled = bool(getattr(settings, "LIVENESS_ENABLED", False))
    if not enabled:
        return {
            "enabled": False,
            "ready": False,
            "status": STATUS_DISABLED,
            "message": CONSUMER_MESSAGES[STATUS_DISABLED],
            "required_on_attendance": False,
        }

    info = liveness_service.info()
    available = bool(info.get("available"))
    return {
        "enabled": True,
        "ready": available,
        "status": "READY" if available else STATUS_UNAVAILABLE,
        "message": (
            "Kiểm tra khuôn mặt đã sẵn sàng."
            if available
            else CONSUMER_MESSAGES[STATUS_UNAVAILABLE]
        ),
        "required_on_attendance": bool(info.get("required_on_attendance")),
    }


@router.get("/model-info", summary="Chi tiết model Liveness (ADMIN)")
def liveness_model_info(
    _: Admin = Depends(require_admin),
    refresh: bool = False,
) -> Dict[str, Any]:
    """Thông tin kỹ thuật model liveness: shape, thứ tự lớp, phiên bản, trạng thái."""
    info = liveness_service.info(refresh=refresh)
    return {"success": True, "data": info}
