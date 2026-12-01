from datetime import date, datetime
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, ConfigDict, Field


VALID_WORKER_STATUSES = ("ACTIVE", "INACTIVE", "SUSPENDED")
VALID_FACE_REG_STATUSES = ("NOT_REGISTERED", "REGISTERING", "REGISTERED", "REGISTRATION_FAILED")
VALID_POSE_TYPES = ("FRONT", "LEFT", "RIGHT")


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
    face_image_base64: Optional[str] = Field(None, description="Ảnh đại diện hồ sơ dạng Base64 từ webcam")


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
    face_image_base64: Optional[str] = Field(None, description="Ảnh hồ sơ mới dạng Base64")


class FacePoseFrameInput(BaseModel):
    """Một frame ảnh khuôn mặt theo tư thế dùng trong quy trình chuẩn bị Phase 2."""
    pose_type: str = Field(..., description="Tư thế: FRONT, LEFT, RIGHT")
    image_base64: str = Field(..., description="Ảnh khuôn mặt dạng Base64")


class FaceRegistrationPrepareRequest(BaseModel):
    """Yêu cầu thu thập frame đa góc chuẩn bị cho ArcFace (Phase 2)."""
    frames: List[FacePoseFrameInput] = Field(..., min_length=1, max_length=9)
    is_re_register: bool = Field(False, description="Đánh dấu đây là thao tác đăng ký lại khuôn mặt")


class FacePoseQualityResult(BaseModel):
    pose_type: str
    accepted: bool
    width: int = 0
    height: int = 0
    blur_score: float = 0.0
    brightness: float = 0.0
    saved_path: Optional[str] = None
    message: str


class FaceRegistrationPrepareResponse(BaseModel):
    success: bool
    worker_id: int
    worker_code: str
    face_registration_status: str
    arcface_integrated: bool = False
    is_re_register: bool = False
    preserved_existing_biometrics: bool = True
    message: str
    pose_results: List[FacePoseQualityResult] = Field(default_factory=list)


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
    face_registration_status: str = "NOT_REGISTERED"
    face_registered_at: Optional[datetime] = None
    face_registration_notes: Optional[str] = None
    has_face_embedding: bool = False
    status: str
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)

    @classmethod
    def from_orm_worker(cls, worker: Any) -> "WorkerResponse":
        data = cls.model_validate(worker)
        data.has_face_embedding = bool(getattr(worker, "face_embedding", None))
        return data


class WorkerCreateResponse(BaseModel):
    """Schema phản hồi sau khi đăng ký/cập nhật công nhân thành công."""
    success: bool = True
    message: str = "Đăng ký công nhân thành công"
    data: WorkerResponse


class WorkerListResponse(BaseModel):
    """Schema phản hồi danh sách công nhân."""
    success: bool = True
    total: int
    data: List[WorkerResponse]


class WorkerStatsSummaryResponse(BaseModel):
    """Thống kê hồ sơ nhân sự & trạng thái đăng ký khuôn mặt cho HR Dashboard."""
    success: bool = True
    total_workers: int
    active_workers: int
    inactive_workers: int
    face_not_registered: int
    face_registering: int
    face_registered: int
    face_registration_failed: int
    by_department: List[Dict[str, Any]] = Field(default_factory=list)
    by_work_area: List[Dict[str, Any]] = Field(default_factory=list)
