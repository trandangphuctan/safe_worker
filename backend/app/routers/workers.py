"""
Workers API Router - Quản lý hồ sơ công nhân.

Phân quyền:
- ADMIN: Toàn quyền (xem, thêm, sửa, xóa, khuôn mặt).
- HR: Xem danh sách, thêm và cập nhật thông tin/ảnh khuôn mặt theo quyền; KHÔNG ĐƯỢC XÓA CÔNG NHÂN.
"""

import logging
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request, HTTPException, status
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.models.admin import Admin
from backend.app.repositories.audit_log_repository import audit_log_repository
from backend.app.schemas.worker import (
    WorkerCreateRequest,
    WorkerCreateResponse,
    WorkerResponse,
    WorkerListResponse,
    WorkerUpdateRequest,
)
from backend.app.services.auth_service import require_admin, require_hr_or_admin
from backend.app.services.worker_service import worker_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/workers", tags=["Workers"])


@router.post("", response_model=WorkerCreateResponse, summary="Đăng ký công nhân mới")
def register_worker(
    data: WorkerCreateRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Admin = Depends(require_hr_or_admin),
):
    """
    Đăng ký hồ sơ công nhân mới vào hệ thống.
    Cho phép cả ADMIN và HR thực hiện.
    """
    worker = worker_service.register_worker(db=db, data=data)

    ip = request.client.host if request.client else None
    audit_log_repository.log(
        db=db,
        username=current_user.username,
        role=getattr(current_user, "role", "ADMIN"),
        action="REGISTER_WORKER",
        user_id=current_user.id,
        target_type="WORKER",
        target_id=str(worker.id),
        details=(
            f"Đăng ký công nhân '{worker.worker_code} - {worker.full_name}'"
            + (f", phòng ban: {worker.department}" if worker.department else "")
        ),
        ip_address=ip,
    )

    return WorkerCreateResponse(
        success=True,
        message="Đăng ký công nhân thành công",
        data=WorkerResponse.model_validate(worker)
    )


@router.get("", response_model=WorkerListResponse, summary="Danh sách công nhân")
def list_workers(
    department: Optional[str] = Query(None, description="Lọc theo phòng ban"),
    skip: int = Query(0, ge=0, description="Bỏ qua bao nhiêu bản ghi"),
    limit: int = Query(100, ge=1, le=500, description="Số lượng bản ghi tối đa"),
    db: Session = Depends(get_db),
    current_user: Admin = Depends(require_hr_or_admin),
):
    """Lấy danh sách công nhân. Hỗ trợ ADMIN và HR."""
    # Nếu HR có phạm vi quản lý giới hạn khác "ALL"
    filter_dept = department
    if getattr(current_user, "role", "ADMIN") == "HR":
        user_scope = getattr(current_user, "department_scope", "ALL")
        if user_scope and user_scope != "ALL" and not department:
            filter_dept = user_scope

    workers, total = worker_service.list_workers(db=db, department=filter_dept, skip=skip, limit=limit)
    return WorkerListResponse(
        success=True,
        total=total,
        data=[WorkerResponse.model_validate(w) for w in workers]
    )


@router.get("/check-code/{worker_code}", summary="Kiểm tra mã công nhân trùng")
def check_worker_code(
    worker_code: str,
    db: Session = Depends(get_db),
    _: Admin = Depends(require_hr_or_admin),
):
    """Kiểm tra mã công nhân đã tồn tại trong hệ thống chưa."""
    from backend.app.repositories.worker_repository import worker_repository
    existing = worker_repository.get_by_worker_code(db, worker_code.strip().upper())
    return {
        "worker_code": worker_code.strip().upper(),
        "exists": existing is not None
    }


@router.get("/{worker_id}", response_model=WorkerResponse, summary="Chi tiết công nhân")
def get_worker(
    worker_id: int,
    db: Session = Depends(get_db),
    _: Admin = Depends(require_hr_or_admin),
):
    """Lấy thông tin chi tiết một công nhân theo ID."""
    worker = worker_service.get_worker(db=db, worker_id=worker_id)
    return WorkerResponse.model_validate(worker)


@router.put("/{worker_id}", response_model=WorkerCreateResponse, summary="Cập nhật công nhân")
def update_worker(
    worker_id: int,
    data: WorkerUpdateRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Admin = Depends(require_hr_or_admin),
):
    """Cập nhật thông tin hồ sơ và ảnh công nhân. Cho phép cả ADMIN và HR."""
    worker = worker_service.update_worker(db=db, worker_id=worker_id, data=data)

    ip = request.client.host if request.client else None
    audit_log_repository.log(
        db=db,
        username=current_user.username,
        role=getattr(current_user, "role", "ADMIN"),
        action="UPDATE_WORKER",
        user_id=current_user.id,
        target_type="WORKER",
        target_id=str(worker.id),
        details=f"Cập nhật thông tin công nhân '{worker.worker_code} - {worker.full_name}'",
        ip_address=ip,
    )

    return WorkerCreateResponse(
        success=True,
        message="Cập nhật thông tin công nhân thành công",
        data=WorkerResponse.model_validate(worker)
    )


@router.delete("/{worker_id}", summary="Xóa công nhân (Admin only)")
def delete_worker(
    worker_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Admin = Depends(require_admin),
):
    """Xóa hồ sơ công nhân khỏi hệ thống. CHỈ QUẢN TRỊ VIÊN (ADMIN) MỚI CÓ QUYỀN."""
    worker = worker_service.get_worker(db=db, worker_id=worker_id)
    code_name = f"{worker.worker_code} - {worker.full_name}"

    worker_service.delete_worker(db=db, worker_id=worker_id)

    ip = request.client.host if request.client else None
    audit_log_repository.log(
        db=db,
        username=current_user.username,
        role="ADMIN",
        action="DELETE_WORKER",
        user_id=current_user.id,
        target_type="WORKER",
        target_id=str(worker_id),
        details=f"Đã xóa công nhân '{code_name}'",
        ip_address=ip,
    )

    return {
        "success": True,
        "message": f"Đã xóa công nhân '{code_name}' thành công"
    }
