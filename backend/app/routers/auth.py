from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.models.admin import Admin
from backend.app.repositories.audit_log_repository import audit_log_repository
from backend.app.schemas.admin import (
    AdminLoginRequest,
    LoginResponse,
    AdminResponse,
    ChangePasswordRequest,
)
from backend.app.services.auth_service import (
    auth_service,
    get_current_user,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/login", response_model=LoginResponse, summary="Đăng nhập chung (Admin & HR)")
def login(
    login_data: AdminLoginRequest,
    request: Request,
    db: Session = Depends(get_db)
):
    """Xác thực tài khoản Admin hoặc HR và cấp Bearer Token có chứa Role."""
    try:
        user, token = auth_service.authenticate_admin(db=db, login_data=login_data)
        ip = request.client.host if request.client else None

        # Ghi nhật ký đăng nhập
        try:
            audit_log_repository.log(
                db=db,
                username=user.username,
                role=getattr(user, "role", "ADMIN"),
                action="LOGIN",
                user_id=user.id,
                target_type="AUTH",
                target_id=str(user.id),
                details=f"Đăng nhập thành công với vai trò {getattr(user, 'role', 'ADMIN')}",
                ip_address=ip,
            )
        except Exception:
            pass

        return LoginResponse(
            success=True,
            message="Đăng nhập thành công",
            access_token=token,
            token_type="bearer",
            admin=AdminResponse.model_validate(user)
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Lỗi máy chủ cơ sở dữ liệu: {str(e)}"
        )


@router.get("/me", response_model=AdminResponse, summary="Thông tin người dùng hiện tại")
def get_me(
    current_user: Admin = Depends(get_current_user)
):
    """Lấy thông tin tài khoản đang đăng nhập (bao gồm vai trò ADMIN / HR)."""
    return AdminResponse.model_validate(current_user)


@router.put("/change-password", summary="Đổi mật khẩu người dùng")
def change_password(
    data: ChangePasswordRequest,
    request: Request,
    current_user: Admin = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Đổi mật khẩu tài khoản hiện tại."""
    if data.new_password != data.confirm_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Mật khẩu mới và xác nhận mật khẩu không khớp."
        )

    if not auth_service.verify_password(data.old_password, current_user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Mật khẩu hiện tại không đúng."
        )

    if data.new_password == data.old_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Mật khẩu mới không được trùng với mật khẩu hiện tại."
        )

    new_hash = auth_service.hash_password(data.new_password)
    current_user.password_hash = new_hash
    db.commit()

    ip = request.client.host if request.client else None
    try:
        audit_log_repository.log(
            db=db,
            username=current_user.username,
            role=getattr(current_user, "role", "ADMIN"),
            action="CHANGE_PASSWORD",
            user_id=current_user.id,
            target_type="AUTH",
            target_id=str(current_user.id),
            details="Người dùng đã đổi mật khẩu thành công",
            ip_address=ip,
        )
    except Exception:
        pass

    return {
        "success": True,
        "message": "Đổi mật khẩu thành công. Vui lòng đăng nhập lại."
    }


@router.post("/logout", summary="Đăng xuất")
def logout(
    request: Request,
    current_user: Admin = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Xác nhận đăng xuất tài khoản."""
    ip = request.client.host if request.client else None
    try:
        audit_log_repository.log(
            db=db,
            username=current_user.username,
            role=getattr(current_user, "role", "ADMIN"),
            action="LOGOUT",
            user_id=current_user.id,
            target_type="AUTH",
            target_id=str(current_user.id),
            details="Đăng xuất khỏi hệ thống",
            ip_address=ip,
        )
    except Exception:
        pass

    return {
        "success": True,
        "message": "Đăng xuất thành công"
    }
