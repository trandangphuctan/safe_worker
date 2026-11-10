from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.models.admin import Admin
from backend.app.repositories.department_repository import department_repository
from backend.app.repositories.audit_log_repository import audit_log_repository
from backend.app.schemas.department import (
    DepartmentCreate,
    DepartmentUpdate,
    DepartmentResponse,
    DepartmentListResponse,
)
from backend.app.services.auth_service import require_admin, require_hr_or_admin

router = APIRouter(prefix="/departments", tags=["Departments (Phòng ban)"])


@router.get("", response_model=DepartmentListResponse, summary="Danh sách phòng ban")
def list_departments(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
    _: Admin = Depends(require_hr_or_admin),
):
    """Lấy danh sách phòng ban. Cho phép cả ADMIN và HR xem."""
    depts, total = department_repository.get_all(db, skip=skip, limit=limit)
    return DepartmentListResponse(
        success=True,
        total=total,
        data=[DepartmentResponse.model_validate(d) for d in depts]
    )


@router.post("", response_model=DepartmentResponse, summary="Thêm phòng ban mới (Admin only)")
def create_department(
    data: DepartmentCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_admin: Admin = Depends(require_admin),
):
    """Tạo phòng ban mới. Chỉ dành cho ADMIN."""
    existing = department_repository.get_by_code(db, data.code.strip().upper())
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Mã phòng ban '{data.code}' đã tồn tại."
        )

    dept = department_repository.create(
        db=db,
        code=data.code.strip().upper(),
        name=data.name.strip(),
        manager_name=data.manager_name.strip() if data.manager_name else None,
        description=data.description.strip() if data.description else None,
        status=data.status or "ACTIVE",
    )

    ip = request.client.host if request.client else None
    audit_log_repository.log(
        db=db,
        username=current_admin.username,
        role="ADMIN",
        action="CREATE_DEPARTMENT",
        user_id=current_admin.id,
        target_type="DEPARTMENT",
        target_id=str(dept.id),
        details=f"Tạo phòng ban '{dept.code} - {dept.name}'",
        ip_address=ip,
    )

    return DepartmentResponse.model_validate(dept)


@router.put("/{dept_id}", response_model=DepartmentResponse, summary="Cập nhật phòng ban (Admin only)")
def update_department(
    dept_id: int,
    data: DepartmentUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_admin: Admin = Depends(require_admin),
):
    """Cập nhật thông tin phòng ban. Chỉ dành cho ADMIN."""
    dept = department_repository.get_by_id(db, dept_id)
    if not dept:
        raise HTTPException(status_code=404, detail="Không tìm thấy phòng ban.")

    updated_dept = department_repository.update(
        db=db,
        dept=dept,
        name=data.name,
        manager_name=data.manager_name,
        description=data.description,
        status=data.status,
    )

    ip = request.client.host if request.client else None
    audit_log_repository.log(
        db=db,
        username=current_admin.username,
        role="ADMIN",
        action="UPDATE_DEPARTMENT",
        user_id=current_admin.id,
        target_type="DEPARTMENT",
        target_id=str(dept.id),
        details=f"Cập nhật phòng ban '{dept.code} - {dept.name}'",
        ip_address=ip,
    )

    return DepartmentResponse.model_validate(updated_dept)


@router.delete("/{dept_id}", summary="Xóa phòng ban (Admin only)")
def delete_department(
    dept_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_admin: Admin = Depends(require_admin),
):
    """Xóa phòng ban. Chỉ dành cho ADMIN."""
    dept = department_repository.get_by_id(db, dept_id)
    if not dept:
        raise HTTPException(status_code=404, detail="Không tìm thấy phòng ban.")

    code_name = f"{dept.code} - {dept.name}"
    department_repository.delete(db, dept)

    ip = request.client.host if request.client else None
    audit_log_repository.log(
        db=db,
        username=current_admin.username,
        role="ADMIN",
        action="DELETE_DEPARTMENT",
        user_id=current_admin.id,
        target_type="DEPARTMENT",
        target_id=str(dept_id),
        details=f"Đã xóa phòng ban '{code_name}'",
        ip_address=ip,
    )

    return {"success": True, "message": f"Đã xóa phòng ban '{code_name}' thành công."}

