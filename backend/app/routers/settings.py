from fastapi import APIRouter, Depends, Request, HTTPException
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.models.admin import Admin
from backend.app.repositories.system_setting_repository import system_setting_repository
from backend.app.repositories.audit_log_repository import audit_log_repository
from backend.app.schemas.system_setting import (
    SettingItem,
    SettingsListResponse,
    SettingsUpdateRequest,
)
from backend.app.services.auth_service import require_admin, require_hr_or_admin

router = APIRouter(prefix="/settings", tags=["System Settings (Cấu hình hệ thống)"])


@router.get("", response_model=SettingsListResponse, summary="Lấy danh sách cấu hình hệ thống")
def get_settings(
    db: Session = Depends(get_db),
    _: Admin = Depends(require_hr_or_admin),
):
    """Lấy danh sách cấu hình hệ thống (giờ làm, giờ nghỉ trưa, v.v.). Admin & HR đều xem được."""
    items = system_setting_repository.get_all(db)
    return SettingsListResponse(
        success=True,
        data=[SettingItem.model_validate(s) for s in items]
    )


@router.put("", summary="Cập nhật cấu hình hệ thống (Admin only)")
def update_settings(
    data: SettingsUpdateRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_admin: Admin = Depends(require_admin),
):
    """
    Cập nhật các cấu hình hệ thống: giờ ca làm, giờ nghỉ trưa, ngưỡng PPE.
    CHỈ DÀNH CHO ADMIN. HR KHÔNG ĐƯỢC PHÉP.
    """
    updated_keys = []
    for k, v in data.settings.items():
        system_setting_repository.set(db, key=k, value=str(v).strip())
        updated_keys.append(k)

    ip = request.client.host if request.client else None
    audit_log_repository.log(
        db=db,
        username=current_admin.username,
        role="ADMIN",
        action="UPDATE_SYSTEM_SETTINGS",
        user_id=current_admin.id,
        target_type="SYSTEM_SETTINGS",
        target_id="GLOBAL",
        details=f"Cập nhật các tham số cấu hình: {', '.join(updated_keys)}",
        ip_address=ip,
    )

    return {
        "success": True,
        "message": "Cập nhật cấu hình hệ thống thành công.",
        "updated_keys": updated_keys,
    }

