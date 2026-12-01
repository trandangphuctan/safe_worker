from fastapi import APIRouter, Depends, HTTPException, Request, Query, status
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.models.admin import Admin
from backend.app.repositories.admin_repository import admin_repository
from backend.app.repositories.audit_log_repository import audit_log_repository
from backend.app.schemas.admin import (
    AdminCreate,
    AdminUpdate,
    AdminResponse,
    AdminListResponse,
)
from backend.app.services.auth_service import (
    auth_service,
    require_admin,
)

router = APIRouter(prefix="/accounts", tags=["Account Management (Admin Only)"])


@router.get("", response_model=AdminListResponse, summary="Danh sách tài khoản hệ thống (Admin & HR)")
def list_accounts(
    role: str = Query(None, description="Lọc theo vai trò: ADMIN hoặc HR"),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
    _: Admin = Depends(require_admin),
):
    """Lấy danh sách các tài khoản người dùng hệ thống. Yêu cầu quyền ADMIN."""
    users, total = admin_repository.get_all(db, role=role, skip=skip, limit=limit)
    return AdminListResponse(
        success=True,
        total=total,
        data=[AdminResponse.model_validate(u) for u in users]
    )


@router.post("", response_model=AdminResponse, summary="Tạo tài khoản người dùng mới (HR / Admin)")
def create_account(
    data: AdminCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_admin: Admin = Depends(require_admin),
):
    """Tạo tài khoản quản trị hoặc nhân sự mới. Yêu cầu quyền ADMIN."""
    existing = admin_repository.get_by_username(db, data.username.strip())
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Tên đăng nhập '{data.username}' đã tồn tại trong hệ thống."
        )

    role_val = data.role.strip().upper()
    if role_val not in ("ADMIN", "HR"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Vai trò (role) không hợp lệ. Chỉ chấp nhận ADMIN hoặc HR."
        )

    hashed_pw = auth_service.hash_password(data.password)
    new_user = admin_repository.create(
        db=db,
        username=data.username.strip(),
        password_hash=hashed_pw,
        full_name=data.full_name.strip(),
        role=role_val,
        status=data.status or "ACTIVE",
        department_scope=data.department_scope or "ALL",
        email=data.email.strip() if data.email else None,
        phone=data.phone.strip() if data.phone else None,
    )

    ip = request.client.host if request.client else None
    audit_log_repository.log(
        db=db,
        username=current_admin.username,
        role="ADMIN",
        action="CREATE_ACCOUNT",
        user_id=current_admin.id,
        target_type="ADMIN",
        target_id=str(new_user.id),
        details=f"Tạo tài khoản '{new_user.username}' với vai trò {new_user.role}",
        ip_address=ip,
    )

    return AdminResponse.model_validate(new_user)


@router.get("/{account_id}", response_model=AdminResponse, summary="Chi tiết tài khoản")
def get_account(
    account_id: int,
    db: Session = Depends(get_db),
    _: Admin = Depends(require_admin),
):
    """Lấy chi tiết một tài khoản theo ID. Yêu cầu quyền ADMIN."""
    user = admin_repository.get_by_id(db, account_id)
    if not user:
        raise HTTPException(status_code=404, detail="Không tìm thấy tài khoản.")
    return AdminResponse.model_validate(user)


@router.put("/{account_id}", response_model=AdminResponse, summary="Cập nhật tài khoản")
def update_account(
    account_id: int,
    data: AdminUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_admin: Admin = Depends(require_admin),
):
    """Cập nhật thông tin, vai trò, trạng thái khóa, hoặc đổi mật khẩu tài khoản. Yêu cầu quyền ADMIN."""
    user = admin_repository.get_by_id(db, account_id)
    if not user:
        raise HTTPException(status_code=404, detail="Không tìm thấy tài khoản.")

    # Không cho phép khóa tài khoản admin đang đăng nhập
    if user.id == current_admin.id and data.status == "LOCKED":
        raise HTTPException(
            status_code=400,
            detail="Bạn không thể tự khóa chính tài khoản đang đăng nhập."
        )

    role_val = data.role.strip().upper() if data.role else None
    if role_val is not None and role_val not in ("ADMIN", "HR"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Vai trò (role) không hợp lệ. Chỉ chấp nhận ADMIN hoặc HR."
        )

    status_val = data.status.strip().upper() if data.status else None
    if status_val is not None and status_val not in ("ACTIVE", "LOCKED"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Trạng thái tài khoản không hợp lệ. Chỉ chấp nhận ACTIVE hoặc LOCKED."
        )

    pw_hash = auth_service.hash_password(data.password) if data.password else None

    updated_user = admin_repository.update(
        db=db,
        admin=user,
        full_name=data.full_name.strip() if data.full_name else None,
        role=role_val,
        status=status_val,
        department_scope=data.department_scope.strip() if data.department_scope else None,
        email=data.email.strip() if data.email is not None and data.email.strip() else data.email,
        phone=data.phone.strip() if data.phone is not None and data.phone.strip() else data.phone,
        password_hash=pw_hash,
    )

    ip = request.client.host if request.client else None
    audit_log_repository.log(
        db=db,
        username=current_admin.username,
        role="ADMIN",
        action="UPDATE_ACCOUNT",
        user_id=current_admin.id,
        target_type="ADMIN",
        target_id=str(updated_user.id),
        details=f"Cập nhật tài khoản '{updated_user.username}', role={updated_user.role}, status={updated_user.status}",
        ip_address=ip,
    )

    return AdminResponse.model_validate(updated_user)


@router.delete("/{account_id}", summary="Xóa tài khoản")
def delete_account(
    account_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_admin: Admin = Depends(require_admin),
):
    """Xóa một tài khoản khỏi hệ thống. Yêu cầu quyền ADMIN."""
    user = admin_repository.get_by_id(db, account_id)
    if not user:
        raise HTTPException(status_code=404, detail="Không tìm thấy tài khoản.")

    if user.id == current_admin.id:
        raise HTTPException(
            status_code=400,
            detail="Bạn không thể tự xóa chính tài khoản đang đăng nhập."
        )

    username_deleted = user.username
    admin_repository.delete(db, user)

    ip = request.client.host if request.client else None
    audit_log_repository.log(
        db=db,
        username=current_admin.username,
        role="ADMIN",
        action="DELETE_ACCOUNT",
        user_id=current_admin.id,
        target_type="ADMIN",
        target_id=str(account_id),
        details=f"Đã xóa tài khoản '{username_deleted}'",
        ip_address=ip,
    )

    return {
        "success": True,
        "message": f"Đã xóa tài khoản '{username_deleted}' thành công."
    }

