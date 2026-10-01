"""
FastAPI Router for YOLO11 PPE Detection.
Provides endpoints for detecting PPE in webcam frames and inspecting model status.
"""

from typing import List, Optional, Any, Dict
from pydantic import BaseModel, Field
from fastapi import APIRouter, HTTPException

from backend.app.services.ppe_detection_service import ppe_detection_service

router = APIRouter(prefix="/ppe", tags=["PPE Detection"])


class PPEDetectionRequest(BaseModel):
    image_base64: str = Field(..., description="Ảnh dạng Base64 từ webcam")
    return_annotated: bool = Field(True, description="Có trả về ảnh đã vẽ bounding box hay không")


class WorkerPPEDetail(BaseModel):
    worker_id: int
    person_bbox: List[float]
    person_confidence: float
    has_helmet: bool
    has_safety_vest: bool
    helmet_status: str
    safety_vest_status: str
    ppe_pass: bool
    helmet_detection: Optional[Dict[str, Any]] = None
    vest_detection: Optional[Dict[str, Any]] = None


class PPEDetectionResponse(BaseModel):
    success: bool
    ppe_pass: bool
    status: str
    status_message: str
    helmet: bool
    safety_vest: bool
    workers_count: int
    workers: List[WorkerPPEDetail]
    detections: List[Dict[str, Any]]
    inference_time_ms: float
    fps: float
    annotated_image_base64: Optional[str] = None


@router.post("/detect", response_model=PPEDetectionResponse, summary="Chạy YOLO11 phát hiện PPE trên frame ảnh")
def detect_ppe(payload: PPEDetectionRequest):
    """
    Tiếp nhận frame ảnh từ webcam (Base64) và thực hiện phân tích PPE:
    - Nhận diện 5 class (person, helmet, safety_vest, no_helmet, no_vest)
    - Liên kết không gian giữa person và PPE tương ứng
    - Xác định trạng thái PPE: ĐẠT / KHÔNG ĐẠT / Không có công nhân
    - Đo thời gian inference và FPS
    """
    try:
        result = ppe_detection_service.detect_base64(
            payload.image_base64,
            return_annotated=payload.return_annotated
        )
        return PPEDetectionResponse(**result)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi phân tích PPE: {str(e)}")


@router.get("/info", summary="Xem thông tin và cấu hình model YOLO PPE")
def get_ppe_info():
    """Lấy thông tin trạng thái tải model, đường dẫn weights, class mapping và confidence threshold."""
    return ppe_detection_service.get_model_info()
