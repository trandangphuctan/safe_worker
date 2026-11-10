from typing import Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.models.admin import Admin
from backend.app.repositories.audit_log_repository import audit_log_repository
from backend.app.schemas.audit_log import (
    AuditLogResponse,
    AuditLogListResponse,
)
from backend.app.services.auth_service import require_admin

router = APIRouter(prefix="/audit-logs", tags=["Audit Logs (Nhật ký hệ thống)"])


@router.get("", response_model=AuditLogListResponse, summary="Xem nhật ký thao tác và bảo mật (Admin only)")
def get_audit_logs(
    action: Optional[str] = Query(None, description="Lọc theo hành động"),
    role: Optional[str] = Query(None, description="Lọc theo vai trò"),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
    _: Admin = Depends(require_admin),
):
    """Lấy danh sách nhật ký kiểm tra hệ thống. Chỉ dành cho Quản trị viên (ADMIN)."""
    logs, total = audit_log_repository.get_logs(
        db=db, action=action, role=role, skip=skip, limit=limit
    )
    return AuditLogListResponse(
        success=True,
        total=total,
        data=[AuditLogResponse.model_validate(l) for l in logs]
    )

