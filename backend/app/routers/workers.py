"""
Workers API Router - Quản lý hồ sơ công nhân và chuẩn bị đăng ký khuôn mặt (Phase 2 ready).

Phân quyền:
- HR: Quản lý nhân sự (xem, thêm, sửa, khóa/ngừng hoạt động, chuẩn bị đăng ký khuôn mặt)
  trong phạm vi `department_scope` được cấp. KHÔNG ĐƯỢC XÓA CÔNG NHÂN.
- ADMIN: Toàn quyền giám sát & xóa công nhân.
"""

import logging
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.models.admin import Admin
from backend.app.repositories.audit_log_repository import audit_log_repository
from backend.app.repositories.worker_repository import worker_repository
from backend.app.schemas.worker import (
    WorkerCreateRequest,
    WorkerCreateResponse,
    WorkerResponse,
    WorkerListResponse,
    WorkerUpdateRequest,
    WorkerStatsSummaryResponse,
    FaceRegistrationPrepareRequest,
    FaceRegistrationPrepareResponse,
)
from backend.app.services.auth_service import (
    require_admin,
    require_hr_or_admin,
    resolve_department_scope,
    enforce_department_scope,
)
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
    """Đăng ký hồ sơ công nhân mới vào hệ thống, tuân thủ department_scope của HR."""
    scoped_dept = resolve_department_scope(current_user, data.department)
    if scoped_dept is not None and not data.department:
        data.department = scoped_dept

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
        data=WorkerResponse.from_orm_worker(worker),
    )


@router.get("/summary", response_model=WorkerStatsSummaryResponse, summary="Thống kê hồ sơ & trạng thái khuôn mặt")
def get_workers_summary(
    department: Optional[str] = Query(None, description="Lọc theo phòng ban"),
    db: Session = Depends(get_db),
    current_user: Admin = Depends(require_hr_or_admin),
):
    """Thống kê số lượng công nhân theo trạng thái làm việc, trạng thái khuôn mặt, phòng ban và khu vực."""
    filter_dept = resolve_department_scope(current_user, department)
    summary = worker_repository.get_hr_summary(db, department=filter_dept)
    return WorkerStatsSummaryResponse(success=True, **summary)


@router.get("", response_model=WorkerListResponse, summary="Danh sách công nhân")
def list_workers(
    department: Optional[str] = Query(None, description="Lọc theo phòng ban"),
    work_area: Optional[str] = Query(None, description="Lọc theo khu vực làm việc"),
    status: Optional[str] = Query(None, description="Lọc theo trạng thái công nhân"),
    face_registration_status: Optional[str] = Query(None, description="Lọc theo trạng thái đăng ký khuôn mặt"),
    search: Optional[str] = Query(None, description="Tìm kiếm theo mã hoặc họ tên"),
    skip: int = Query(0, ge=0, description="Bỏ qua bao nhiêu bản ghi"),
    limit: int = Query(100, ge=1, le=500, description="Số lượng bản ghi tối đa"),
    db: Session = Depends(get_db),
    current_user: Admin = Depends(require_hr_or_admin),
):
    """Lấy danh sách công nhân kèm tìm kiếm, lọc đa điều kiện và phân trang."""
    filter_dept = resolve_department_scope(current_user, department)
    workers, total = worker_service.list_workers(
        db=db,
        department=filter_dept,
        work_area=work_area,
        status=status,
        face_registration_status=face_registration_status,
        search=search,
        skip=skip,
        limit=limit,
    )
    return WorkerListResponse(
        success=True,
        total=total,
        data=[WorkerResponse.from_orm_worker(w) for w in workers],
    )


@router.get("/check-code/{worker_code}", summary="Kiểm tra mã công nhân trùng")
def check_worker_code(
    worker_code: str,
    db: Session = Depends(get_db),
    _: Admin = Depends(require_hr_or_admin),
):
    """Kiểm tra mã công nhân đã tồn tại trong hệ thống chưa."""
    existing = worker_repository.get_by_worker_code(db, worker_code.strip().upper())
    return {
        "worker_code": worker_code.strip().upper(),
        "exists": existing is not None,
    }


@router.get("/{worker_id}", response_model=WorkerResponse, summary="Chi tiết công nhân")
def get_worker(
    worker_id: int,
    db: Session = Depends(get_db),
    current_user: Admin = Depends(require_hr_or_admin),
):
    """Lấy thông tin chi tiết một công nhân theo ID (kiểm tra department_scope)."""
    worker = worker_service.get_worker(db=db, worker_id=worker_id)
    enforce_department_scope(current_user, worker.department, "hồ sơ công nhân")
    return WorkerResponse.from_orm_worker(worker)


@router.put("/{worker_id}", response_model=WorkerCreateResponse, summary="Cập nhật công nhân")
def update_worker(
    worker_id: int,
    data: WorkerUpdateRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Admin = Depends(require_hr_or_admin),
):
    """Cập nhật thông tin hồ sơ công nhân (tuân thủ department_scope của HR)."""
    existing = worker_service.get_worker(db=db, worker_id=worker_id)
    enforce_department_scope(current_user, existing.department, "hồ sơ công nhân")
    if data.department is not None:
        resolve_department_scope(current_user, data.department)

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
        details=f"Cập nhật thông tin công nhân '{worker.worker_code} - {worker.full_name}' (status={worker.status})",
        ip_address=ip,
    )

    return WorkerCreateResponse(
        success=True,
        message="Cập nhật thông tin công nhân thành công",
        data=WorkerResponse.from_orm_worker(worker),
    )


@router.post(
    "/{worker_id}/face-registration/prepare",
    response_model=FaceRegistrationPrepareResponse,
    summary="Thu thập frame đa góc chuẩn bị đăng ký khuôn mặt (Phase 2)",
)
def prepare_worker_face_registration(
    worker_id: int,
    data: FaceRegistrationPrepareRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Admin = Depends(require_hr_or_admin),
):
    """
    HR thu thập 3 góc khuôn mặt (FRONT, LEFT, RIGHT) bằng webcam.
    Đánh giá chất lượng ảnh bằng OpenCV và đưa vào trạng thái REGISTERING (chờ ArcFace Phase 2).
    Không tạo embedding giả và không tự đánh dấu REGISTERED.
    """
    worker = worker_service.get_worker(db=db, worker_id=worker_id)
    enforce_department_scope(current_user, worker.department, "đăng ký khuôn mặt")

    res = worker_service.prepare_face_registration(
        db=db,
        worker=worker,
        frames=data.frames,
        is_re_register=data.is_re_register,
    )

    ip = request.client.host if request.client else None
    action_name = "RE_REGISTER_FACE_PREPARE" if data.is_re_register else "PREPARE_FACE_REGISTRATION"
    audit_log_repository.log(
        db=db,
        username=current_user.username,
        role=getattr(current_user, "role", "ADMIN"),
        action=action_name,
        user_id=current_user.id,
        target_type="WORKER",
        target_id=str(worker.id),
        details=f"{action_name} cho '{worker.worker_code}' -> status={res.face_registration_status}, ok={res.success}",
        ip_address=ip,
    )
    return res


@router.post(
    "/{worker_id}/face-registration/cancel",
    response_model=WorkerCreateResponse,
    summary="Hủy phiên chuẩn bị đăng ký khuôn mặt",
)
def cancel_worker_face_registration(
    worker_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Admin = Depends(require_hr_or_admin),
):
    """Hủy phiên đăng ký khuôn mặt đang chuẩn bị; giữ nguyên embedding đang hoạt động (nếu có)."""
    worker = worker_service.get_worker(db=db, worker_id=worker_id)
    enforce_department_scope(current_user, worker.department, "hồ sơ khuôn mặt")

    updated = worker_service.cancel_face_registration(db, worker)

    ip = request.client.host if request.client else None
    audit_log_repository.log(
        db=db,
        username=current_user.username,
        role=getattr(current_user, "role", "ADMIN"),
        action="CANCEL_FACE_REGISTRATION",
        user_id=current_user.id,
        target_type="WORKER",
        target_id=str(worker.id),
        details=f"Hủy chuẩn bị đăng ký khuôn mặt '{worker.worker_code}' -> status={updated.face_registration_status}",
        ip_address=ip,
    )

    return WorkerCreateResponse(
        success=True,
        message="Đã hủy phiên chuẩn bị đăng ký khuôn mặt.",
        data=WorkerResponse.from_orm_worker(updated),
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
        "message": f"Đã xóa công nhân '{code_name}' thành công",
    }
