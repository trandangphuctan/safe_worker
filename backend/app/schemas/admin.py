from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict, Field


class AdminBase(BaseModel):
    username: str = Field(..., min_length=3, max_length=50, description="Tên đăng nhập")
    full_name: str = Field(..., min_length=1, max_length=100, description="Họ và tên")


class AdminCreate(AdminBase):
    password: str = Field(..., min_length=6, description="Mật khẩu khởi tạo")


class AdminResponse(AdminBase):
    id: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class AdminLoginRequest(BaseModel):
    username: str = Field(..., description="Tên đăng nhập quản trị viên")
    password: str = Field(..., description="Mật khẩu")


class LoginResponse(BaseModel):
    success: bool = True
    message: str = "Đăng nhập thành công"
    access_token: str
    token_type: str = "bearer"
    admin: AdminResponse


class ChangePasswordRequest(BaseModel):
    old_password: str = Field(..., min_length=1, description="Mật khẩu hiện tại")
    new_password: str = Field(..., min_length=6, description="Mật khẩu mới (tối thiểu 6 ký tự)")
    confirm_password: str = Field(..., min_length=6, description="Xác nhận mật khẩu mới")
