from datetime import date, datetime
from typing import Optional, List
from pydantic import BaseModel, Field


# ──────────────────────────────────────────────
# REQUEST SCHEMAS
# ──────────────────────────────────────────────

class AttendanceCaptureRequest(BaseModel):
    """Request ghi nhận chấm công từ kiosk."""
    worker_code: str = Field(..., description="Mã công nhân tự nhập tại kiosk")
    action_type: str = Field(..., description="Loại điểm danh: CHECK_IN hoặc CHECK_OUT")
    image_base64: str = Field(..., description="Dữ liệu ảnh dạng Base64 từ webcam")


class ChangePasswordRequest(BaseModel):
    """Request đổi mật khẩu admin."""
    old_password: str = Field(..., min_length=1, description="Mật khẩu hiện tại")
    new_password: str = Field(..., min_length=6, description="Mật khẩu mới (tối thiểu 6 ký tự)")
    confirm_password: str = Field(..., min_length=6, description="Xác nhận mật khẩu mới")


# ──────────────────────────────────────────────
# RESPONSE SCHEMAS
# ──────────────────────────────────────────────

class AttendanceCaptureResponse(BaseModel):
    """Response sau khi ghi nhận chấm công."""
    success: bool
    action_type: str
    message: str
    timestamp: str
    worker_code: Optional[str] = None
    worker_name: Optional[str] = None
    image_filename: str
    ppe_pass: Optional[bool] = None
    ppe_status: Optional[str] = None
    overall_status: Optional[str] = None
    helmet: Optional[bool] = None
    safety_vest: Optional[bool] = None
    reasons: Optional[List[str]] = Field(default_factory=list)


class AttendanceCheckResponse(BaseModel):
    """Thông tin một lần chấm công (check-in hoặc check-out)."""
    id: int
    action_type: str
    helmet_detected: Optional[bool] = None
    vest_detected: Optional[bool] = None
    ppe_confidence: Optional[float] = None
    result: str
    image_path: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True


class AttendanceRecordResponse(BaseModel):
    """Bản ghi chấm công một ngày của một công nhân."""
    id: int
    worker_id: int
    worker_code: str
    worker_name: str
    department: Optional[str] = None
    work_date: date
    check_in: Optional[datetime] = None
    check_out: Optional[datetime] = None
    status: str
    checks: List[AttendanceCheckResponse] = Field(default_factory=list)
    created_at: datetime

    class Config:
        from_attributes = True


class AttendanceListResponse(BaseModel):
    """Response danh sách chấm công."""
    success: bool = True
    total: int
    date_filter: Optional[str] = None
    data: List[AttendanceRecordResponse]


class AttendanceStatsResponse(BaseModel):
    """Thống kê chấm công tổng quan."""
    today: str
    total_check_in: int
    total_check_out: int
    total_ppe_pass: int
    total_ppe_fail: int
    total_workers: int
    attendance_rate: float
