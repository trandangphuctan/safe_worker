"""
Worker Service - Business logic cho quản lý công nhân.
Hỗ trợ cả Admin và HR (có thể lọc theo phạm vi phòng ban).
"""

import base64
import logging
import os
import re
from datetime import datetime
from typing import Tuple, Optional, List

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.models.worker import Worker
from backend.app.repositories.worker_repository import worker_repository
from backend.app.schemas.worker import WorkerCreateRequest, WorkerUpdateRequest

logger = logging.getLogger(__name__)


class WorkerService:
    """Business logic service cho quản lý công nhân."""

    @staticmethod
    def _validate_phone(phone: Optional[str]) -> bool:
        """Kiểm tra số điện thoại hợp lệ (Việt Nam)."""
        if not phone:
            return True
        phone_clean = phone.strip().replace(" ", "").replace("-", "")
        pattern = r'^(0|\+84)\d{9,10}$'
        return bool(re.match(pattern, phone_clean))

    @staticmethod
    def _save_face_image(worker_code: str, image_base64: str) -> str:
        """Lưu ảnh khuôn mặt từ base64 vào thư mục storage/workers/."""
        try:
            img_str = image_base64
            if "," in img_str:
                img_str = img_str.split(",")[1]

            image_bytes = base64.b64decode(img_str)

            if len(image_bytes) < 100:
                raise ValueError("Dữ liệu ảnh quá nhỏ, không hợp lệ.")

            from io import BytesIO
            from PIL import Image as _PILImage
            try:
                with _PILImage.open(BytesIO(image_bytes)) as pil_img:
                    pil_img.verify()
            except Exception:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Dữ liệu ảnh không đúng định dạng hình ảnh hợp lệ."
                )

            os.makedirs(settings.WORKER_IMAGE_PATH, exist_ok=True)
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"{worker_code}_{timestamp}.jpg"
            file_path = os.path.join(settings.WORKER_IMAGE_PATH, filename)

            with open(file_path, "wb") as f:
                f.write(image_bytes)

            logger.info(f"[WorkerService] Đã lưu ảnh công nhân: {file_path}")
            return f"{settings.WORKER_IMAGE_PATH}/{filename}".replace("\\", "/")

        except base64.binascii.Error:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Dữ liệu ảnh base64 không hợp lệ."
            )
        except Exception as e:
            logger.error(f"[WorkerService] Lỗi lưu ảnh: {e}")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Không thể lưu ảnh công nhân."
            )

    def register_worker(self, db: Session, data: WorkerCreateRequest) -> Worker:
        """Đăng ký công nhân mới."""
        worker_code = data.worker_code.strip().upper()
        if not worker_code:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Mã công nhân không được để trống."
            )

        full_name = data.full_name.strip()
        if not full_name:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Vui lòng nhập họ tên."
            )

        department = data.department.strip() if data.department else None

        if data.phone and not self._validate_phone(data.phone):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Số điện thoại không hợp lệ (ví dụ: 0901234567)."
            )

        if not data.face_image_base64 or not data.face_image_base64.strip():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Vui lòng chụp ảnh công nhân."
            )

        existing = worker_repository.get_by_worker_code(db, worker_code)
        if existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Mã công nhân đã tồn tại."
            )

        face_image_path = self._save_face_image(worker_code, data.face_image_base64)
        face_embedding_json = None

        worker = worker_repository.create(
            db=db,
            worker_code=worker_code,
            full_name=full_name,
            date_of_birth=data.date_of_birth,
            gender=data.gender if data.gender else None,
            phone=data.phone.strip() if data.phone else None,
            department=department,
            work_area=data.work_area.strip() if data.work_area else None,
            position=data.position.strip() if data.position else None,
            hire_date=data.hire_date,
            face_image=face_image_path,
            face_embedding=face_embedding_json,
            status=data.status or "ACTIVE"
        )

        logger.info(f"[WorkerService] Đã đăng ký công nhân: {worker_code} - {full_name}")
        return worker

    def get_worker(self, db: Session, worker_id: int) -> Worker:
        """Lấy thông tin công nhân theo ID."""
        worker = worker_repository.get_by_id(db, worker_id)
        if not worker:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Không tìm thấy công nhân."
            )
        return worker

    def get_worker_by_code(self, db: Session, worker_code: str) -> Worker:
        """Lấy thông tin công nhân theo mã công nhân."""
        worker = worker_repository.get_by_worker_code(db, worker_code)
        if not worker:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Không tìm thấy công nhân."
            )
        return worker

    def list_workers(
        self,
        db: Session,
        department: Optional[str] = None,
        skip: int = 0,
        limit: int = 100,
    ) -> Tuple[List[Worker], int]:
        """Lấy danh sách công nhân."""
        return worker_repository.get_all(db, department=department, skip=skip, limit=limit)

    def update_worker(self, db: Session, worker_id: int, data: WorkerUpdateRequest) -> Worker:
        """Cập nhật thông tin công nhân."""
        worker = self.get_worker(db, worker_id)

        update_data = {}

        if data.full_name is not None:
            update_data["full_name"] = data.full_name.strip()
        if data.date_of_birth is not None:
            update_data["date_of_birth"] = data.date_of_birth
        if data.gender is not None:
            update_data["gender"] = data.gender
        if data.phone is not None:
            if data.phone and not self._validate_phone(data.phone):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Số điện thoại không hợp lệ."
                )
            update_data["phone"] = data.phone.strip() if data.phone else None
        if data.department is not None:
            update_data["department"] = data.department.strip() if data.department else None
        if data.work_area is not None:
            update_data["work_area"] = data.work_area.strip() if data.work_area else None
        if data.position is not None:
            update_data["position"] = data.position.strip() if data.position else None
        if data.hire_date is not None:
            update_data["hire_date"] = data.hire_date
        if data.status is not None:
            update_data["status"] = data.status

        if data.face_image_base64:
            face_image_path = self._save_face_image(worker.worker_code, data.face_image_base64)
            update_data["face_image"] = face_image_path

        worker = worker_repository.update(db, worker, update_data)
        logger.info(f"[WorkerService] Đã cập nhật công nhân ID={worker_id}")
        return worker

    def delete_worker(self, db: Session, worker_id: int) -> None:
        """Xóa công nhân."""
        worker = self.get_worker(db, worker_id)
        worker_repository.delete(db, worker)
        logger.info(f"[WorkerService] Đã xóa công nhân ID={worker_id}, code={worker.worker_code}")


worker_service = WorkerService()
