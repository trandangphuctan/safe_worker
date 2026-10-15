from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.models.admin import Admin
from backend.app.schemas.admin import (
    AdminLoginRequest,
    LoginResponse,
    AdminResponse,
)
from backend.app.services.auth_service import (
    auth_service,
    get_current_admin,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/login", response_model=LoginResponse, summary="Đăng nhập quản trị viên")
def login(
    login_data: AdminLoginRequest,
    db: Session = Depends(get_db)
):
    """Xác thực tài khoản quản trị viên và cấp Bearer Token truy cập hệ thống."""
    try:
        admin, token = auth_service.authenticate_admin(db=db, login_data=login_data)
        return LoginResponse(
            success=True,
            message="Đăng nhập thành công",
            access_token=token,
            token_type="bearer",
            admin=AdminResponse.model_validate(admin)
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Lỗi cơ sở dữ liệu MySQL: Hãy kiểm tra MySQL đã được bật chưa ({str(e)})"
        )


@router.get("/me", response_model=AdminResponse, summary="Thông tin quản trị viên hiện tại")
def get_me(
    current_admin: Admin = Depends(get_current_admin)
):
    """Lấy thông tin tài khoản quản trị viên đang đăng nhập thông qua Bearer Token."""
    return AdminResponse.model_validate(current_admin)


@router.post("/logout", summary="Đăng xuất quản trị viên")
def logout(
    _: Admin = Depends(get_current_admin)
):
    """Xác nhận đăng xuất tài khoản quản trị viên."""
    return {
        "success": True,
        "message": "Đăng xuất thành công"
    }
