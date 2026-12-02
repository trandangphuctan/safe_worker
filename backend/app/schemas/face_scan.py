"""Pydantic schemas cho quét khuôn mặt 3D & ArcFace enrollment (v2.1)."""

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field

VALID_SCAN_POSES = ("FRONT", "LEFT", "RIGHT", "FINAL")
VALID_SCAN_TYPES = ("RGB_ESTIMATED_MESH", "DEPTH_SENSOR_MESH")

# Trạng thái đăng ký khuôn mặt (workers.face_registration_status)
FACE_STATUS_NOT_REGISTERED = "NOT_REGISTERED"
FACE_STATUS_SCANNING = "SCANNING"
FACE_STATUS_SCAN_COMPLETED = "SCAN_COMPLETED"
FACE_STATUS_PROCESSING = "PROCESSING"
FACE_STATUS_REGISTERED = "REGISTERED"
FACE_STATUS_WAITING_FOR_MODEL = "WAITING_FOR_MODEL"
FACE_STATUS_REGISTRATION_FAILED = "REGISTRATION_FAILED"

# `REGISTERING` là trạng thái legacy của API prepare (v2.0) — vẫn được hiển thị
# nhưng luồng quét 3D mới không dùng.
VALID_FACE_STATUSES = (
    FACE_STATUS_NOT_REGISTERED,
    FACE_STATUS_SCANNING,
    FACE_STATUS_SCAN_COMPLETED,
    FACE_STATUS_PROCESSING,
    FACE_STATUS_REGISTERED,
    FACE_STATUS_WAITING_FOR_MODEL,
    FACE_STATUS_REGISTRATION_FAILED,
    "REGISTERING",
)

FACE_STATUS_LABELS = {
    FACE_STATUS_NOT_REGISTERED: "Chưa đăng ký",
    FACE_STATUS_SCANNING: "Đang quét 3D",
    FACE_STATUS_SCAN_COMPLETED: "Đã quét xong",
    FACE_STATUS_PROCESSING: "Đang xử lý",
    FACE_STATUS_REGISTERED: "Đã đăng ký",
    FACE_STATUS_WAITING_FOR_MODEL: "Chờ model ArcFace",
    FACE_STATUS_REGISTRATION_FAILED: "Đăng ký thất bại",
    "REGISTERING": "Chờ Phase 2 (legacy)",
}


class ScanFrameInput(BaseModel):
    """Một frame trong quá trình quét: ảnh + hình học landmark."""

    image_base64: str = Field(..., description="Ảnh JPEG base64 (frame gốc từ webcam)")
    landmarks: List[List[float]] = Field(
        default_factory=list,
        description="478 landmark chuẩn hoá [x, y, z] từ MediaPipe Face Landmarker",
    )
    keypoints5: List[List[float]] = Field(
        default_factory=list,
        description="5 điểm (mắt trái, mắt phải, mũi, khoé miệng trái, khoé miệng phải) theo pixel",
    )
    transform_matrix: Optional[List[float]] = Field(
        None, description="Ma trận biến đổi 4x4 (column-major) head -> camera"
    )
    yaw: float = Field(0.0, description="Góc quay ngang (độ), dương = quay sang phải chủ thể")
    pitch: float = Field(0.0)
    roll: float = Field(0.0)
    timestamp_ms: Optional[int] = None
    quality_hint: Optional[float] = Field(
        None, ge=0.0, le=1.0, description="Điểm chất lượng do trình duyệt ước lượng"
    )
    face_count: int = Field(
        1, ge=0, le=8, description="Số khuôn mặt phát hiện trong frame (1 = hợp lệ)"
    )


class PoseUploadRequest(BaseModel):
    """Dữ liệu của một góc quét (FRONT / LEFT / RIGHT / FINAL)."""

    pose: str = Field(..., description="FRONT | LEFT | RIGHT | FINAL")
    frames: List[ScanFrameInput] = Field(..., min_length=1, max_length=12)
    topology_edges: Optional[List[List[int]]] = Field(
        None,
        description="Danh sách cạnh tesselation của MediaPipe (chỉ cần gửi ở góc đầu tiên)",
    )
    coverage: Optional[Dict[str, Any]] = Field(
        None, description="Thống kê bao phủ do trình duyệt đo (yaw/pitch range, số frame)"
    )


class FaceScanStartRequest(BaseModel):
    is_re_register: bool = False
    scan_type: str = Field("RGB_ESTIMATED_MESH", description="RGB_ESTIMATED_MESH | DEPTH_SENSOR_MESH")
    device_info: Optional[Dict[str, Any]] = None
    consent_ack: bool = Field(
        False, description="HR xác nhận công nhân đã đồng ý thu thập dữ liệu sinh trắc học"
    )


class FaceScanModelInfo(BaseModel):
    model_format: str
    file_path: str
    file_size_bytes: Optional[int] = None
    vertex_count: Optional[int] = None
    triangle_count: Optional[int] = None
    point_count: Optional[int] = None
    is_primary: bool = False
    model_version: Optional[str] = None
    download_url: Optional[str] = None


class FaceScanSessionInfo(BaseModel):
    scan_id: str
    worker_id: int
    worker_code: str
    status: str
    scan_type: str
    poses_received: List[str] = Field(default_factory=list)
    progress_percent: int = 0
    frames_accepted: int = 0
    frames_rejected: int = 0
    landmark_count: Optional[int] = None
    vertex_count: Optional[int] = None
    triangle_count: Optional[int] = None
    quality_score: Optional[float] = None
    pose_coverage: Optional[Dict[str, Any]] = None
    arcface_status: str = "PENDING"
    arcface_model_version: Optional[str] = None
    embeddings_created: int = 0
    face_registration_status: str = FACE_STATUS_NOT_REGISTERED
    models: List[FaceScanModelInfo] = Field(default_factory=list)
    message: str = ""
    error_message: Optional[str] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class FaceScanStartResponse(BaseModel):
    success: bool = True
    message: str
    session: FaceScanSessionInfo
    arcface_available: bool = False
    scan_type: str = "RGB_ESTIMATED_MESH"


class PoseUploadResponse(BaseModel):
    success: bool
    message: str
    session: FaceScanSessionInfo
    accepted_frames: int = 0
    rejected_frames: int = 0
    frame_results: List[Dict[str, Any]] = Field(default_factory=list)


class FaceScanCompleteResponse(BaseModel):
    success: bool
    message: str
    session: FaceScanSessionInfo
    arcface_integrated: bool = False
    registered: bool = False
    warnings: List[str] = Field(default_factory=list)


class FaceScanCapabilitiesResponse(BaseModel):
    success: bool = True
    arcface: Dict[str, Any]
    face_mesh: Dict[str, Any]
    depth_supported: bool = False
    scan_type_default: str = "RGB_ESTIMATED_MESH"
    disclaimer: str = (
        "Webcam RGB không cung cấp chiều sâu thật. Mô hình 3D là lưới ƯỚC LƯỢNG "
        "từ landmark MediaPipe, không phải bản tái tạo hình học chính xác."
    )


class FaceConsentRequest(BaseModel):
    consent_version: str = "1.0"
    method: str = "HR_WITNESSED"
    notes: Optional[str] = None
    granted: bool = True


class FaceConsentResponse(BaseModel):
    success: bool = True
    worker_id: int
    consent_granted: bool
    consent_version: Optional[str] = None
    granted_by: Optional[str] = None
    granted_at: Optional[datetime] = None
    message: str = ""


class FaceScanDeleteResponse(BaseModel):
    success: bool = True
    message: str
    deleted_files: int = 0
