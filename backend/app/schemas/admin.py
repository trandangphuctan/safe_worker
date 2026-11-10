from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, ConfigDict, Field


class AdminBase(BaseModel):
    username: str = Field(..., min_length=3, max_length=50, description="Tên đăng nhập")
    full_name: str = Field(..., min_length=1, max_length=100, description="Họ và tên")
    role: str = Field("HR", description="Vai trò: ADMIN hoặc HR")
    status: str = Field("ACTIVE", description="Trạng thái: ACTIVE hoặc LOCKED")
    department_scope: Optional[str] = Field("ALL", description="Phạm vi phòng ban (ALL hoặc mã phòng ban)")
    email: Optional[str] = Field(None, max_length=100)
    phone: Optional[str] = Field(None, max_length=20)


class AdminCreate(AdminBase):
    password: str = Field(..., min_length=6, description="Mật khẩu khởi tạo")


class AdminUpdate(BaseModel):
    full_name: Optional[str] = None
    role: Optional[str] = None
    status: Optional[str] = None
    department_scope: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    password: Optional[str] = Field(None, min_length=6)


class AdminResponse(AdminBase):
    id: int
    created_at: datetime
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class AdminListResponse(BaseModel):
    success: bool = True
    total: int
    data: List[AdminResponse]


class AdminLoginRequest(BaseModel):
    username: str = Field(..., description="Tên đăng nhập quản trị viên hoặc HR")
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
