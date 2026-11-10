from datetime import date, datetime
from typing import Optional, List
from pydantic import BaseModel, ConfigDict, Field


class WorkerCreateRequest(BaseModel):
    """Schema cho yêu cầu đăng ký công nhân mới."""
    worker_code: str = Field(..., min_length=1, max_length=50, description="Mã công nhân (duy nhất)")
    full_name: str = Field(..., min_length=1, max_length=100, description="Họ và tên")
    date_of_birth: Optional[date] = Field(None, description="Ngày sinh")
    gender: Optional[str] = Field(None, max_length=10, description="Giới tính")
    phone: Optional[str] = Field(None, max_length=20, description="Số điện thoại")
    department: Optional[str] = Field(None, max_length=100, description="Bộ phận")
    work_area: Optional[str] = Field(None, max_length=100, description="Khu vực làm việc")
    position: Optional[str] = Field(None, max_length=100, description="Chức vụ")
    hire_date: Optional[date] = Field(None, description="Ngày vào làm")
    status: str = Field("ACTIVE", max_length=20, description="Trạng thái công nhân")
    face_image_base64: Optional[str] = Field(None, description="Ảnh khuôn mặt dạng Base64 từ webcam")


class WorkerUpdateRequest(BaseModel):
    """Schema cho yêu cầu cập nhật thông tin công nhân."""
    full_name: Optional[str] = Field(None, min_length=1, max_length=100)
    date_of_birth: Optional[date] = None
    gender: Optional[str] = Field(None, max_length=10)
    phone: Optional[str] = Field(None, max_length=20)
    department: Optional[str] = Field(None, max_length=100)
    work_area: Optional[str] = Field(None, max_length=100)
    position: Optional[str] = Field(None, max_length=100)
    hire_date: Optional[date] = None
    status: Optional[str] = Field(None, max_length=20)
    face_image_base64: Optional[str] = Field(None, description="Ảnh khuôn mặt mới dạng Base64")


class WorkerResponse(BaseModel):
    """Schema phản hồi thông tin một công nhân."""
    id: int
    worker_code: str
    full_name: str
    date_of_birth: Optional[date] = None
    gender: Optional[str] = None
    phone: Optional[str] = None
    department: Optional[str] = None
    work_area: Optional[str] = None
    position: Optional[str] = None
    hire_date: Optional[date] = None
    face_image: Optional[str] = None
    status: str
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class WorkerCreateResponse(BaseModel):
    """Schema phản hồi sau khi đăng ký công nhân thành công."""
    success: bool = True
    message: str = "Đăng ký công nhân thành công"
    data: WorkerResponse


class WorkerListResponse(BaseModel):
    """Schema phản hồi danh sách công nhân."""
    success: bool = True
    total: int
    data: List[WorkerResponse]
