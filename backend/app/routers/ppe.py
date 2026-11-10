"""
FastAPI Router for YOLO11 PPE Detection.
Provides endpoints for detecting PPE in webcam frames and inspecting model status.
Standardized 3-state PPE evaluation schema with full backward compatibility.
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
    person_id: Optional[int] = None
    person_bbox: List[float]
    bbox: Optional[Dict[str, float]] = None
    person_confidence: float
    has_helmet: bool
    has_safety_vest: bool
    helmet_status: str
    safety_vest_status: str
    vest_status: Optional[str] = None
    overall_status: Optional[str] = None
    ppe_pass: bool
    helmet_detection: Optional[Dict[str, Any]] = None
    vest_detection: Optional[Dict[str, Any]] = None
    confidence: Optional[Dict[str, Optional[float]]] = None
    reasons: Optional[List[str]] = Field(default_factory=list)
    reason: Optional[List[str]] = Field(default_factory=list)

    class Config:
        extra = "allow"


class PPEDetectionResponse(BaseModel):
    success: bool
    ppe_pass: bool
    status: str
    overall_status: Optional[str] = None
    status_message: str
    message: Optional[str] = None
    helmet: bool
    safety_vest: bool
    helmet_status: Optional[str] = None
    vest_status: Optional[str] = None
    workers_count: int
    workers: List[WorkerPPEDetail]
    detections: List[Dict[str, Any]]
    unassigned_ppe: Optional[List[Dict[str, Any]]] = Field(default_factory=list)
    inference_time_ms: float
    fps: float
    annotated_image_base64: Optional[str] = None

    class Config:
        extra = "allow"


@router.post("/detect", response_model=PPEDetectionResponse, summary="Chạy YOLO11 phát hiện PPE trên frame ảnh")
def detect_ppe(payload: PPEDetectionRequest):
    """
    Tiếp nhận frame ảnh từ webcam (Base64) và thực hiện phân tích PPE:
    - Nhận diện 5 class (person, helmet, safety_vest, no_helmet, no_vest)
    - Liên kết không gian giữa person và PPE tương ứng
    - Xác định trạng thái PPE 3 ngôi: COMPLIANT, NON_COMPLIANT, UNKNOWN
    - Tổng hợp trạng thái toàn khung hình (multi-person, không PASS khi không có người)
    - Đo thời gian inference và FPS
    """
    try:
        result = ppe_detection_service.detect_base64(
            payload.image_base64,
            return_annotated=payload.return_annotated
        )
        # Bổ sung các alias để bảo đảm tương thích với schema chuẩn hóa
        if "overall_status" in result and not result.get("message"):
            result["message"] = result.get("status_message")
            
        for w in result.get("workers", []):
            if "reasons" in w and not w.get("reason"):
                w["reason"] = w["reasons"]
            if "person_bbox" in w and not w.get("bbox"):
                b = w["person_bbox"]
                w["bbox"] = {"x1": b[0], "y1": b[1], "x2": b[2], "y2": b[3]}

        return PPEDetectionResponse(**result)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi phân tích PPE: {str(e)}")


@router.get("/info", summary="Xem thông tin và cấu hình model YOLO PPE")
def get_ppe_info():
    """Lấy thông tin trạng thái tải model, đường dẫn weights, class mapping và confidence threshold."""
    return ppe_detection_service.get_model_info()
