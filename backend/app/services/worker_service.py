"""
Worker Service - Business logic cho quản lý công nhân.

Quy trình đăng ký công nhân (Phase 1 - Hiện tại):
1. Validate dữ liệu đầu vào
2. Kiểm tra mã công nhân trùng lặp
3. Xử lý ảnh khuôn mặt (lưu file từ base64)
4. Lưu thông tin công nhân vào database (face_embedding = NULL)

Quy trình đăng ký công nhân (Phase 2 - Tương lai):
1. Validate dữ liệu đầu vào
2. Kiểm tra mã công nhân trùng lặp
3. YOLOv11 → Phát hiện khuôn mặt trong ảnh
4. MiniFASNet → Kiểm tra liveness (chống giả mạo)
5. ArcFace → Trích xuất face embedding vector
6. Lưu ảnh + embedding vào database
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
from backend.app.services.face_service import face_service

logger = logging.getLogger(__name__)


class WorkerService:
    """Business logic service cho quản lý công nhân."""

    @staticmethod
    def _validate_phone(phone: Optional[str]) -> bool:
        """Kiểm tra số điện thoại hợp lệ (Việt Nam)."""
        if not phone:
            return True  # Cho phép NULL
        phone_clean = phone.strip().replace(" ", "").replace("-", "")
        pattern = r'^(0|\+84)\d{9,10}$'
        return bool(re.match(pattern, phone_clean))

    @staticmethod
    def _save_face_image(worker_code: str, image_base64: str) -> str:
        """
        Lưu ảnh khuôn mặt từ base64 vào thư mục storage/workers/.

        Args:
            worker_code: Mã công nhân (dùng để đặt tên file).
            image_base64: Dữ liệu ảnh dạng base64 (có thể có header data:image/...).

        Returns:
            Đường dẫn tương đối của file ảnh đã lưu (dùng forward slash).

        Raises:
            HTTPException: Nếu không thể lưu ảnh.
        """
        try:
            # Bóc tách header base64 nếu có (data:image/jpeg;base64,...)
            img_str = image_base64
            if "," in img_str:
                img_str = img_str.split(",")[1]

            image_bytes = base64.b64decode(img_str)

            if len(image_bytes) < 100:
                raise ValueError("Dữ liệu ảnh quá nhỏ, không hợp lệ.")

            # Đảm bảo thư mục storage/workers/ tồn tại
            os.makedirs(settings.WORKER_IMAGE_PATH, exist_ok=True)

            # Tạo tên file duy nhất: CN001_20261001_143025.jpg
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"{worker_code}_{timestamp}.jpg"
            file_path = os.path.join(settings.WORKER_IMAGE_PATH, filename)

            with open(file_path, "wb") as f:
                f.write(image_bytes)

            logger.info(f"[WorkerService] Đã lưu ảnh công nhân: {file_path}")

            # Trả về đường dẫn tương đối với forward slash (cross-platform)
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
        """
        Đăng ký công nhân mới.

        Quy trình Phase 1:
        1. Validate mã công nhân, họ tên, số điện thoại
        2. Kiểm tra mã công nhân trùng
        3. Validate và lưu ảnh khuôn mặt từ base64
        4. Lưu vào database (face_embedding = NULL)

        Args:
            db: Database session.
            data: Dữ liệu đăng ký công nhân.

        Returns:
            Worker: Bản ghi công nhân đã tạo.

        Raises:
            HTTPException: Nếu dữ liệu không hợp lệ hoặc mã công nhân trùng.
        """
        # 1. Validate mã công nhân
        worker_code = data.worker_code.strip().upper()
        if not worker_code:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Mã công nhân không được để trống."
            )

        # 2. Validate họ tên
        full_name = data.full_name.strip()
        if not full_name:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Vui lòng nhập họ tên."
            )

        # 3. Validate bộ phận (bắt buộc)
        department = data.department.strip() if data.department else None
        if not department:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Bộ phận không được để trống."
            )

        # 4. Validate số điện thoại
        if data.phone and not self._validate_phone(data.phone):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Số điện thoại không hợp lệ (ví dụ: 0901234567)."
            )

        # 5. Validate ảnh khuôn mặt (bắt buộc ở Phase 1)
        if not data.face_image_base64 or not data.face_image_base64.strip():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Vui lòng chụp ảnh công nhân."
            )

        # 6. Kiểm tra mã công nhân trùng
        existing = worker_repository.get_by_worker_code(db, worker_code)
        if existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Mã công nhân đã tồn tại."
            )

        # 7. Lưu ảnh khuôn mặt
        face_image_path = self._save_face_image(worker_code, data.face_image_base64)

        # =========================================================
        # PHASE 2 HOOK - Tích hợp AI (chưa triển khai)
        # =========================================================
        # Sau khi có model weights, bỏ comment và implement tại đây:
        #
        # if face_service.is_available:
        #     # Bước A: YOLOv11 - Phát hiện khuôn mặt
        #     img_bytes = base64.b64decode(data.face_image_base64.split(",")[-1])
        #     face_box = face_service.detect_face(img_bytes)
        #     if face_box is None:
        #         raise HTTPException(400, "Không phát hiện khuôn mặt trong ảnh. Vui lòng chụp lại.")
        #
        #     # Bước B: MiniFASNet - Kiểm tra liveness (chống giả mạo)
        #     liveness_score = face_service.check_liveness(img_bytes)
        #     if liveness_score is not None and liveness_score < settings.LIVENESS_THRESHOLD:
        #         raise HTTPException(400, "Phát hiện giả mạo khuôn mặt. Vui lòng thử lại với người thật.")
        #
        #     # Bước C: ArcFace - Trích xuất face embedding vector
        #     embedding_vector = face_service.extract_embedding(img_bytes)
        #     face_embedding_json = json.dumps(embedding_vector) if embedding_vector else None
        # else:
        #     face_embedding_json = None  # Phase 1: để NULL
        # =========================================================

        face_embedding_json = None  # Phase 1: ArcFace chưa tích hợp

        # 8. Lưu vào database
        worker = worker_repository.create(
            db=db,
            worker_code=worker_code,
            full_name=full_name,
            date_of_birth=data.date_of_birth,
            gender=data.gender if data.gender else None,
            phone=data.phone.strip() if data.phone else None,
            department=department,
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

    def list_workers(self, db: Session, skip: int = 0, limit: int = 100) -> Tuple[List[Worker], int]:
        """Lấy danh sách công nhân."""
        workers = worker_repository.get_all(db, skip=skip, limit=limit)
        total = worker_repository.count(db)
        return workers, total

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
        if data.position is not None:
            update_data["position"] = data.position.strip() if data.position else None
        if data.hire_date is not None:
            update_data["hire_date"] = data.hire_date
        if data.status is not None:
            update_data["status"] = data.status

        # Cập nhật ảnh mới nếu có
        if data.face_image_base64:
            face_image_path = self._save_face_image(worker.worker_code, data.face_image_base64)
            update_data["face_image"] = face_image_path
            # Phase 2: Cập nhật embedding mới khi có model

        worker = worker_repository.update(db, worker, update_data)
        logger.info(f"[WorkerService] Đã cập nhật công nhân ID={worker_id}")
        return worker

    def delete_worker(self, db: Session, worker_id: int) -> None:
        """Xóa công nhân."""
        worker = self.get_worker(db, worker_id)
        worker_repository.delete(db, worker)
        logger.info(f"[WorkerService] Đã xóa công nhân ID={worker_id}, code={worker.worker_code}")


# Singleton instance
worker_service = WorkerService()
