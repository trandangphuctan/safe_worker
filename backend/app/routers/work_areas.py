from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.models.admin import Admin
from backend.app.repositories.work_area_repository import work_area_repository
from backend.app.repositories.audit_log_repository import audit_log_repository
from backend.app.schemas.work_area import (
    WorkAreaCreate,
    WorkAreaUpdate,
    WorkAreaResponse,
    WorkAreaListResponse,
)
from backend.app.services.auth_service import require_admin, require_hr_or_admin

router = APIRouter(prefix="/work-areas", tags=["Work Areas (Khu vực làm việc)"])


@router.get("", response_model=WorkAreaListResponse, summary="Danh sách khu vực làm việc")
def list_work_areas(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
    _: Admin = Depends(require_hr_or_admin),
):
    """Lấy danh sách các khu vực làm việc. Admin & HR có quyền xem."""
    areas, total = work_area_repository.get_all(db, skip=skip, limit=limit)
    return WorkAreaListResponse(
        success=True,
        total=total,
        data=[WorkAreaResponse.model_validate(a) for a in areas]
    )


@router.post("", response_model=WorkAreaResponse, summary="Thêm khu vực làm việc mới (Admin only)")
def create_work_area(
    data: WorkAreaCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_admin: Admin = Depends(require_admin),
):
    """Tạo khu vực làm việc mới. Chỉ dành cho ADMIN."""
    existing = work_area_repository.get_by_code(db, data.code.strip().upper())
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Mã khu vực '{data.code}' đã tồn tại."
        )

    area = work_area_repository.create(
        db=db,
        code=data.code.strip().upper(),
        name=data.name.strip(),
        risk_level=data.risk_level or "MEDIUM",
        description=data.description.strip() if data.description else None,
        status=data.status or "ACTIVE",
    )

    ip = request.client.host if request.client else None
    audit_log_repository.log(
        db=db,
        username=current_admin.username,
        role="ADMIN",
        action="CREATE_WORK_AREA",
        user_id=current_admin.id,
        target_type="WORK_AREA",
        target_id=str(area.id),
        details=f"Tạo khu vực làm việc '{area.code} - {area.name}', rủi ro: {area.risk_level}",
        ip_address=ip,
    )

    return WorkAreaResponse.model_validate(area)


@router.put("/{area_id}", response_model=WorkAreaResponse, summary="Cập nhật khu vực làm việc (Admin only)")
def update_work_area(
    area_id: int,
    data: WorkAreaUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_admin: Admin = Depends(require_admin),
):
    """Cập nhật khu vực làm việc. Chỉ dành cho ADMIN."""
    area = work_area_repository.get_by_id(db, area_id)
    if not area:
        raise HTTPException(status_code=404, detail="Không tìm thấy khu vực làm việc.")

    updated_area = work_area_repository.update(
        db=db,
        area=area,
        name=data.name,
        risk_level=data.risk_level,
        description=data.description,
        status=data.status,
    )

    ip = request.client.host if request.client else None
    audit_log_repository.log(
        db=db,
        username=current_admin.username,
        role="ADMIN",
        action="UPDATE_WORK_AREA",
        user_id=current_admin.id,
        target_type="WORK_AREA",
        target_id=str(area.id),
        details=f"Cập nhật khu vực làm việc '{area.code} - {area.name}'",
        ip_address=ip,
    )

    return WorkAreaResponse.model_validate(updated_area)


@router.delete("/{area_id}", summary="Xóa khu vực làm việc (Admin only)")
def delete_work_area(
    area_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_admin: Admin = Depends(require_admin),
):
    """Xóa khu vực làm việc. Chỉ dành cho ADMIN."""
    area = work_area_repository.get_by_id(db, area_id)
    if not area:
        raise HTTPException(status_code=404, detail="Không tìm thấy khu vực làm việc.")

    code_name = f"{area.code} - {area.name}"
    work_area_repository.delete(db, area)

    ip = request.client.host if request.client else None
    audit_log_repository.log(
        db=db,
        username=current_admin.username,
        role="ADMIN",
        action="DELETE_WORK_AREA",
        user_id=current_admin.id,
        target_type="WORK_AREA",
        target_id=str(area_id),
        details=f"Đã xóa khu vực làm việc '{code_name}'",
        ip_address=ip,
    )

    return {"success": True, "message": f"Đã xóa khu vực làm việc '{code_name}' thành công."}

