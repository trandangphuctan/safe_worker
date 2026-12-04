from datetime import date, datetime
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field


# ──────────────────────────────────────────────
# REQUEST SCHEMAS
# ──────────────────────────────────────────────

class AttendanceCaptureRequest(BaseModel):
    """Request ghi nhận chấm công từ kiosk."""
    worker_code: str = Field(..., description="Mã công nhân (Phase 1 nhập tại kiosk, Phase 2 từ ArcFace)")
    action_type: str = Field(..., description="Loại điểm danh: CHECK_IN hoặc CHECK_OUT")
    image_base64: str = Field(..., description="Dữ liệu ảnh dạng Base64 từ webcam")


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
    image_filename: Optional[str] = None
    ppe_pass: Optional[bool] = None
    ppe_status: Optional[str] = None
    overall_status: Optional[str] = None
    helmet_status: Optional[str] = None
    vest_status: Optional[str] = None
    helmet: Optional[bool] = None
    safety_vest: Optional[bool] = None
    ppe_confidence: Optional[float] = None
    cooldown_active: bool = False
    reasons: Optional[List[str]] = Field(default_factory=list)
    # ── Liveness (Face Anti-Spoofing) — tuỳ chọn, giữ tương thích API cũ ──
    liveness_status: Optional[str] = Field(
        default=None,
        description="LIVE | SPOOF | UNCERTAIN | ERROR | UNAVAILABLE | DISABLED | SKIPPED | NOT_REQUIRED",
    )
    liveness_score: Optional[float] = None
    liveness_message: Optional[str] = None
    liveness_required: bool = False
    # ── Nhận diện danh tính (ArcFace) khi đã có embedding đăng ký ──
    identity_status: Optional[str] = Field(
        default=None,
        description="VERIFIED | MISMATCH | NOT_REGISTERED | SKIPPED | UNAVAILABLE",
    )


class AttendanceCheckResponse(BaseModel):
    """Thông tin một lần chấm công (check-in hoặc check-out)."""
    id: int
    action_type: str
    face_similarity: Optional[float] = None
    liveness_score: Optional[float] = None
    face_status: Optional[str] = None
    helmet_detected: Optional[bool] = None
    vest_detected: Optional[bool] = None
    helmet_status: Optional[str] = None
    vest_status: Optional[str] = None
    ppe_confidence: Optional[float] = None
    result: str
    failure_reason: Optional[str] = None
    work_area: Optional[str] = None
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
    work_area: Optional[str] = None
    work_date: date
    check_in: Optional[datetime] = None
    check_out: Optional[datetime] = None
    work_duration_minutes: Optional[int] = None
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


class PPELogItem(BaseModel):
    """Bản ghi chi tiết kiểm tra PPE phục vụ Admin PPE Monitoring."""
    id: int
    attendance_id: int
    work_date: date
    worker_id: int
    worker_code: str
    worker_name: str
    department: Optional[str] = None
    work_area: Optional[str] = None
    action_type: str
    helmet_status: str
    vest_status: str
    overall_status: str
    ppe_confidence: Optional[float] = None
    failure_reason: Optional[str] = None
    image_path: Optional[str] = None
    created_at: datetime


class PPELogListResponse(BaseModel):
    success: bool = True
    total: int
    data: List[PPELogItem]


class FaceRecognitionLogItem(BaseModel):
    """Bản ghi nhật ký nhận diện khuôn mặt (chuẩn bị Phase 2 ArcFace & MiniFASNet)."""
    id: int
    created_at: datetime
    worker_code: str
    worker_name: str
    action_type: str
    similarity: Optional[float] = None
    liveness_score: Optional[float] = None
    face_status: str
    failure_reason: Optional[str] = None


class FaceRecognitionLogListResponse(BaseModel):
    success: bool = True
    arcface_integrated: bool = False
    minifasnet_integrated: bool = False
    status_message: str
    total: int
    data: List[FaceRecognitionLogItem] = Field(default_factory=list)


class AttendanceStatsResponse(BaseModel):
    """Thống kê chấm công tổng quan (cơ bản)."""
    today: str
    total_check_in: int
    total_check_out: int
    total_ppe_pass: int
    total_ppe_fail: int
    total_workers: int
    attendance_rate: float


class WorkerStatusItem(BaseModel):
    worker_id: int
    worker_code: str
    full_name: str
    department: Optional[str] = None
    work_area: Optional[str] = None
    phone: Optional[str] = None
    check_in: Optional[datetime] = None
    check_out: Optional[datetime] = None
    status: str  # NOT_CHECKED_IN, PRESENT, CHECKED_OUT, LATE, OUTSIDE


class AdminDashboardMetrics(BaseModel):
    today: str
    total_workers: int
    total_workers_all: int = 0
    total_hr_accounts: int
    checked_in_count: int
    not_checked_in_count: int
    checked_out_count: int
    on_time_count: int = 0
    late_count: int = 0
    failed_attendance_count: int = 0
    pending_gate_pass_count: int
    outside_workers_count: int
    overdue_gate_pass_count: int
    ppe_alerts_today: int
    ppe_pass_count: int = 0
    ppe_fail_count: int = 0
    ppe_unknown_count: int = 0
    ppe_pass_rate: float = 0.0
    ppe_fail_rate: float = 0.0
    ppe_unknown_rate: float = 0.0
    attendance_rate: float


class HRDashboardMetrics(BaseModel):
    today: str
    managed_workers_count: int
    total_workers_all: int = 0
    inactive_workers_count: int = 0
    checked_in_count: int
    not_checked_in_count: int
    checked_out_count: int
    late_workers_count: int
    pending_gate_pass_count: int
    outside_workers_count: int
    overdue_gate_pass_count: int
    ppe_alerts_today: int
    face_not_registered: int = 0
    face_registering: int = 0
    face_registered: int = 0
    face_registration_failed: int = 0
    lunch_break_info: str
    work_time_info: str


class ReportRow(BaseModel):
    group_key: str
    total_records: int
    check_in_count: int
    check_out_count: int
    on_time_count: int
    late_count: int
    failed_count: int
    ppe_pass_count: int
    ppe_fail_count: int
    ppe_unknown_count: int
    ppe_pass_rate: float


class AttendanceReportResponse(BaseModel):
    success: bool = True
    group_by: str
    from_date: str
    to_date: str
    total_groups: int
    rows: List[ReportRow] = Field(default_factory=list)
