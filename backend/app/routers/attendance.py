import base64
import os
from datetime import datetime
from typing import Optional
from typing import Optional
from pydantic import BaseModel, Field
from fastapi import APIRouter, HTTPException

from backend.app.config import settings

from backend.app.services.ppe_detection_service import ppe_detection_service

router = APIRouter(prefix="/attendance", tags=["Attendance"])


class AttendanceCaptureRequest(BaseModel):
    action_type: str = Field(..., description="Loại điểm danh: CHECK_IN (Vào ca) hoặc CHECK_OUT (Ra ca)")
    image_base64: str = Field(..., description="Dữ liệu ảnh dạng Base64 từ webcam")
    client_timestamp: Optional[str] = Field(
        None,
        description="Thời gian chụp ảnh từ phía client (ISO 8601). Nếu không có, server tự lấy."
    )
    client_timestamp: Optional[str] = Field(
        None,
        description="Thời gian chụp ảnh từ phía client (ISO 8601). Nếu không có, server tự lấy."
    )


class AttendanceCaptureResponse(BaseModel):
    success: bool
    action_type: str
    message: str
    timestamp: str          # Thời gian hiển thị: DD/MM/YYYY HH:MM:SS
    timestamp_iso: str      # Thời gian ISO để xử lý tiếp: YYYY-MM-DDTHH:MM:SS
    timestamp: str          # Thời gian hiển thị: DD/MM/YYYY HH:MM:SS
    timestamp_iso: str      # Thời gian ISO để xử lý tiếp: YYYY-MM-DDTHH:MM:SS
    image_filename: str
    ppe_pass: Optional[bool] = None
    ppe_status: Optional[str] = None
    helmet: Optional[bool] = None
    safety_vest: Optional[bool] = None


@router.post("/capture", response_model=AttendanceCaptureResponse, summary="Ghi nhận ảnh chấm công từ webcam")
def capture_attendance(data: AttendanceCaptureRequest):
    """
    Tiếp nhận ảnh chụp từ Webcam trạm chấm công (Vào ca / Ra ca).
    Chạy kiểm tra PPE, lưu ảnh và trả về timestamp chính xác của lần chấm công.
    """
    action = data.action_type.upper()
    if action not in ["CHECK_IN", "CHECK_OUT"]:
        raise HTTPException(status_code=400, detail="Loại chấm công phải là CHECK_IN hoặc CHECK_OUT.")

    try:
        # Bóc tách phần header base64 nếu có (data:image/jpeg;base64,...)
        img_str = data.image_base64
        if "," in img_str:
            raw_base64 = img_str.split(",")[1]
        else:
            raw_base64 = img_str

        image_bytes = base64.b64decode(raw_base64)

        # Chạy kiểm tra PPE trực tiếp trên ảnh chụp
        ppe_res = ppe_detection_service.detect_base64(raw_base64, return_annotated=False)

        # Đảm bảo thư mục lưu ảnh tồn tại
        os.makedirs(settings.ATTENDANCE_IMAGE_PATH, exist_ok=True)

        # Xác định thời gian chấm công:
        # Ưu tiên dùng timestamp từ client (đồng hồ thiết bị chấm công),
        # fallback về server time nếu client không gửi.
        # Xác định thời gian chấm công:
        # Ưu tiên dùng timestamp từ client (đồng hồ thiết bị chấm công),
        # fallback về server time nếu client không gửi.
        now = datetime.now()
        if data.client_timestamp:
            try:
                # Hỗ trợ cả ISO string có/không có ms: "2026-10-01T16:30:45.123" hoặc "2026-10-01T16:30:45"
                ts_clean = data.client_timestamp.replace("Z", "").split(".")[0]
                now = datetime.fromisoformat(ts_clean)
            except ValueError:
                pass  # Nếu parse lỗi thì dùng server time

        if data.client_timestamp:
            try:
                # Hỗ trợ cả ISO string có/không có ms: "2026-10-01T16:30:45.123" hoặc "2026-10-01T16:30:45"
                ts_clean = data.client_timestamp.replace("Z", "").split(".")[0]
                now = datetime.fromisoformat(ts_clean)
            except ValueError:
                pass  # Nếu parse lỗi thì dùng server time

        timestamp_str = now.strftime("%Y%m%d_%H%M%S_%f")[:19]
        filename = f"{action.lower()}_{timestamp_str}.jpg"
        file_path = os.path.join(settings.ATTENDANCE_IMAGE_PATH, filename)

        with open(file_path, "wb") as f:
            f.write(image_bytes)

        action_display = "Vào ca" if action == "CHECK_IN" else "Ra ca"
        ppe_msg = f" • Trạng thái: {ppe_res.get('status_message', 'Chưa xác định')}"

        return AttendanceCaptureResponse(
            success=True,
            action_type=action,
            message=f"Đã ghi nhận {action_display} lúc {now.strftime('%H:%M:%S')} ngày {now.strftime('%d/%m/%Y')}{ppe_msg}",
            timestamp=now.strftime("%d/%m/%Y %H:%M:%S"),
            timestamp_iso=now.strftime("%Y-%m-%dT%H:%M:%S"),
            image_filename=filename,
            ppe_pass=ppe_res.get("ppe_pass"),
            ppe_status=ppe_res.get("status_message"),
            helmet=ppe_res.get("helmet"),
            safety_vest=ppe_res.get("safety_vest")
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Lỗi lưu trữ ảnh chấm công: {str(e)}")

