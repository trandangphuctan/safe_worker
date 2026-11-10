"""
PPE Detection Service.
Provides a singleton interface to the YOLO11 PPE Detector.
Loads model once at startup or on first call, handles base64 conversions,
and formats responses according to Safe Worker standards.
"""

import base64
import logging
import os
from typing import Dict, Any, Optional
import cv2
import numpy as np

from backend.app.config import settings
from backend.app.ai.ppe.yolo_detector import PPEDetector, PPEStatus, OverallStatus

logger = logging.getLogger(__name__)


class PPEDetectionService:
    """
    Singleton Service quản lý Detector YOLO11 cho toàn bộ Backend.
    Đảm bảo model chỉ được nạp đúng một lần trong vòng đời ứng dụng.
    """

    _instance: Optional["PPEDetectionService"] = None

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            cls._instance = super(PPEDetectionService, cls).__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self, model_path: Optional[str] = None):
        if self._initialized:
            return

        if model_path is None:
            # Ưu tiên models/yolo/best.pt theo cấu trúc dự án hoặc từ ENV
            self.model_path = os.getenv("YOLO_MODEL_PATH", os.path.join("models", "yolo", "best.pt"))
        else:
            self.model_path = model_path

        # Lấy confidence threshold từ config (.env)
        self.conf_threshold = getattr(settings, "CONFIDENCE_THRESHOLD", 0.35)

        logger.info(f"[PPEDetectionService] Khởi tạo service với model: {self.model_path}, conf: {self.conf_threshold}")
        self.detector = PPEDetector(
            model_path=self.model_path,
            confidence_threshold=self.conf_threshold
        )
        self._initialized = True

    @property
    def is_ready(self) -> bool:
        """Kiểm tra model đã load thành công chưa."""
        return self.detector.is_loaded

    def get_model_info(self) -> Dict[str, Any]:
        """Trả về thông tin metadata của model."""
        return self.detector.get_info()

    @staticmethod
    def decode_base64_to_image(base64_str: str) -> Optional[np.ndarray]:
        """Giải mã chuỗi Base64 thành ảnh OpenCV BGR."""
        try:
            if "," in base64_str:
                base64_str = base64_str.split(",")[1]
            img_bytes = base64.b64decode(base64_str)
            nparr = np.frombuffer(img_bytes, np.uint8)
            img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
            return img
        except Exception as e:
            logger.error(f"[PPEDetectionService] Lỗi decode base64: {e}")
            return None

    @staticmethod
    def encode_image_to_base64(image: np.ndarray, quality: int = 85) -> Optional[str]:
        """Mã hóa ảnh OpenCV BGR thành chuỗi Base64 JPEG."""
        try:
            encode_param = [int(cv2.IMWRITE_JPEG_QUALITY), quality]
            success, buffer = cv2.imencode(".jpg", image, encode_param)
            if not success:
                return None
            return "data:image/jpeg;base64," + base64.b64encode(buffer).decode("utf-8")
        except Exception as e:
            logger.error(f"[PPEDetectionService] Lỗi encode image sang base64: {e}")
            return None

    def detect_frame(self, image: np.ndarray, return_annotated: bool = True) -> Dict[str, Any]:
        """
        Nhận frame dạng numpy array BGR và chạy kiểm tra PPE.
        """
        try:
            result = self.detector.process_frame(image)

            # Chuyển đổi annotated_image sang base64 nếu cần
            annotated_base64 = None
            if return_annotated and result.get("annotated_image") is not None:
                annotated_base64 = self.encode_image_to_base64(result["annotated_image"])

            # Không trả raw numpy array qua JSON API
            result_clean = {k: v for k, v in result.items() if k != "annotated_image"}
            result_clean["annotated_image_base64"] = annotated_base64

            logger.info(
                f"[PPEDetectionService] Processed frame: status={result_clean.get('status')} | "
                f"overall_status={result_clean.get('overall_status')} | "
                f"workers={result_clean.get('workers_count')} | "
                f"ppe_pass={result_clean.get('ppe_pass')}"
            )
            return result_clean
        except Exception as e:
            logger.error(f"[PPEDetectionService] Lỗi khi xử lý frame: {e}", exc_info=True)
            return {
                "success": False,
                "error": f"Lỗi nội bộ khi nhận diện PPE: {str(e)}",
                "ppe_pass": False,
                "status": OverallStatus.UNKNOWN.value,
                "overall_status": OverallStatus.UNKNOWN.value,
                "status_message": "Lỗi nội bộ xử lý ảnh",
                "helmet": False,
                "safety_vest": False,
                "helmet_status": PPEStatus.UNKNOWN.value,
                "vest_status": PPEStatus.UNKNOWN.value,
                "workers_count": 0,
                "workers": [],
                "detections": [],
                "inference_time_ms": 0.0,
                "fps": 0.0,
                "annotated_image_base64": None
            }

    def detect_base64(self, base64_str: str, return_annotated: bool = True) -> Dict[str, Any]:
        """
        Nhận chuỗi Base64 từ frontend/webcam và chạy kiểm tra PPE.
        """
        image = self.decode_base64_to_image(base64_str)
        if image is None:
            logger.warning("[PPEDetectionService] Dữ liệu ảnh base64 không hợp lệ hoặc bị hỏng")
            return {
                "success": False,
                "error": "Dữ liệu ảnh base64 không hợp lệ hoặc bị hỏng.",
                "ppe_pass": False,
                "status": "INVALID_IMAGE",
                "overall_status": OverallStatus.UNKNOWN.value,
                "status_message": "Ảnh không hợp lệ",
                "helmet": False,
                "safety_vest": False,
                "helmet_status": PPEStatus.UNKNOWN.value,
                "vest_status": PPEStatus.UNKNOWN.value,
                "workers_count": 0,
                "workers": [],
                "detections": [],
                "inference_time_ms": 0.0,
                "fps": 0.0,
                "annotated_image_base64": None
            }

        return self.detect_frame(image, return_annotated=return_annotated)


# Khởi tạo Singleton Instance dùng chung
ppe_detection_service = PPEDetectionService()
