"""
Worker Service - Business logic cho quản lý công nhân và quy trình chuẩn bị đăng ký khuôn mặt.
Hỗ trợ phân quyền chặt chẽ theo phạm vi phòng ban của HR.
"""

import base64
import logging
import os
import re
from datetime import datetime
from io import BytesIO
from typing import Tuple, Optional, List

import cv2
import numpy as np
from PIL import Image as _PILImage
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.models.department import Department
from backend.app.models.work_area import WorkArea
from backend.app.models.worker import Worker
from backend.app.repositories.worker_repository import worker_repository
from backend.app.schemas.worker import (
    WorkerCreateRequest,
    WorkerUpdateRequest,
    FacePoseFrameInput,
    FacePoseQualityResult,
    FaceRegistrationPrepareResponse,
    VALID_WORKER_STATUSES,
    VALID_POSE_TYPES,
)

logger = logging.getLogger(__name__)


class WorkerService:
    """Business logic service cho quản lý công nhân."""

    MIN_FACE_FRAME_WIDTH = 160
    MIN_FACE_FRAME_HEIGHT = 160
    MIN_BLUR_VARIANCE = 20.0
    MIN_BRIGHTNESS = 30.0
    MAX_BRIGHTNESS = 235.0

    @staticmethod
    def _validate_phone(phone: Optional[str]) -> bool:
        """Kiểm tra số điện thoại hợp lệ (Việt Nam)."""
        if not phone:
            return True
        phone_clean = phone.strip().replace(" ", "").replace("-", "")
        pattern = r'^(0|\+84)\d{9,10}$'
        return bool(re.match(pattern, phone_clean))

    @staticmethod
    def _validate_age(dob) -> None:
        """
        Kiểm tra công nhân đủ 18 tuổi.
        Raise HTTPException 400 nếu chưa đủ tuổi hoặc ngày sinh tương lai.
        """
        if dob is None:
            return  # Ngày sinh không bắt buộc — bỏ qua khi None
        from datetime import date as _date
        today = _date.today()
        # Chuyển về date nếu là datetime hoặc string
        if hasattr(dob, "date"):
            dob = dob.date()
        if isinstance(dob, str):
            try:
                from datetime import datetime as _dt
                dob = _dt.strptime(dob[:10], "%Y-%m-%d").date()
            except ValueError:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Ngày sinh không đúng định dạng."
                )
        if dob >= today:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Ngày sinh không hợp lệ (không được là ngày hôm nay hoặc tương lai)."
            )
        # Tính đủ 18 tuổi
        birthday_this_year = dob.replace(year=today.year)
        age = today.year - dob.year - (1 if birthday_this_year > today else 0)
        if age < 18:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Công nhân phải đủ 18 tuổi mới được đăng ký (hiện tại {age} tuổi)."
            )

    @staticmethod
    def _decode_image_bytes(image_base64: str) -> bytes:
        img_str = image_base64.strip()
        if "," in img_str:
            img_str = img_str.split(",", 1)[1]
        try:
            image_bytes = base64.b64decode(img_str)
        except Exception:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Dữ liệu ảnh base64 không hợp lệ.",
            )
        if len(image_bytes) < 100:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Dữ liệu ảnh quá nhỏ, không hợp lệ.",
            )
        try:
            with _PILImage.open(BytesIO(image_bytes)) as pil_img:
                pil_img.verify()
        except Exception:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Dữ liệu ảnh không đúng định dạng hình ảnh hợp lệ.",
            )
        return image_bytes

    @classmethod
    def _save_face_image(cls, worker_code: str, image_base64: str, subfolder: str = "", prefix: str = "") -> str:
        """Lưu ảnh khuôn mặt từ base64 vào thư mục storage/workers/."""
        image_bytes = cls._decode_image_bytes(image_base64)
        target_dir = os.path.join(settings.WORKER_IMAGE_PATH, subfolder) if subfolder else settings.WORKER_IMAGE_PATH
        os.makedirs(target_dir, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:19]
        name_part = f"{prefix}_{timestamp}" if prefix else f"{worker_code}_{timestamp}"
        filename = f"{name_part}.jpg"
        file_path = os.path.join(target_dir, filename)
        try:
            with open(file_path, "wb") as f:
                f.write(image_bytes)
        except OSError as e:
            logger.error(f"[WorkerService] Lỗi ghi file ảnh: {e}")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Không thể lưu ảnh công nhân.",
            )
        rel_path = os.path.join(settings.WORKER_IMAGE_PATH, subfolder, filename) if subfolder else os.path.join(settings.WORKER_IMAGE_PATH, filename)
        return rel_path.replace("\\", "/")

    @staticmethod
    def _validate_department_and_area(
        db: Session,
        department: Optional[str],
        work_area: Optional[str],
    ) -> Tuple[Optional[str], Optional[str]]:
        """Kiểm tra phòng ban và khu vực hợp lệ với danh mục nếu danh mục đã được cấu hình."""
        dept_val = department.strip() if department and department.strip() else None
        area_val = work_area.strip() if work_area and work_area.strip() else None

        if dept_val is not None:
            active_depts = db.query(Department).filter(Department.status == "ACTIVE").all()
            if active_depts:
                matched = next(
                    (
                        d for d in active_depts
                        if d.name.strip().lower() == dept_val.lower()
                        or d.code.strip().lower() == dept_val.lower()
                    ),
                    None,
                )
                if not matched:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Phòng ban '{dept_val}' không tồn tại hoặc đã ngừng hoạt động.",
                    )
                dept_val = matched.name

        if area_val is not None:
            active_areas = db.query(WorkArea).filter(WorkArea.status == "ACTIVE").all()
            if active_areas:
                matched_area = next(
                    (
                        a for a in active_areas
                        if a.name.strip().lower() == area_val.lower()
                        or a.code.strip().lower() == area_val.lower()
                    ),
                    None,
                )
                if not matched_area:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Khu vực làm việc '{area_val}' không tồn tại hoặc đã ngừng hoạt động.",
                    )
                area_val = matched_area.name

        return dept_val, area_val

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

        worker_status = (data.status or "ACTIVE").strip().upper()
        if worker_status not in VALID_WORKER_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Trạng thái công nhân không hợp lệ. Chỉ chấp nhận: {', '.join(VALID_WORKER_STATUSES)}.",
            )

        if data.phone and not self._validate_phone(data.phone):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Số điện thoại không hợp lệ (ví dụ: 0901234567)."
            )

        # Kiểm tra đủ 18 tuổi
        self._validate_age(data.date_of_birth)

        existing = worker_repository.get_by_worker_code(db, worker_code)
        if existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Mã công nhân đã tồn tại."
            )

        department, work_area = self._validate_department_and_area(db, data.department, data.work_area)

        face_image_path = None
        if data.face_image_base64 and data.face_image_base64.strip():
            face_image_path = self._save_face_image(worker_code, data.face_image_base64)

        worker = worker_repository.create(
            db=db,
            worker_code=worker_code,
            full_name=full_name,
            date_of_birth=data.date_of_birth,
            gender=data.gender if data.gender else None,
            phone=data.phone.strip() if data.phone else None,
            department=department,
            work_area=work_area,
            position=data.position.strip() if data.position else None,
            hire_date=data.hire_date,
            face_image=face_image_path,
            face_embedding=None,
            face_registration_status="NOT_REGISTERED",
            status=worker_status,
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
        work_area: Optional[str] = None,
        status: Optional[str] = None,
        face_registration_status: Optional[str] = None,
        search: Optional[str] = None,
        skip: int = 0,
        limit: int = 100,
    ) -> Tuple[List[Worker], int]:
        """Lấy danh sách công nhân kèm tìm kiếm, lọc và phân trang."""
        return worker_repository.get_all(
            db,
            department=department,
            work_area=work_area,
            status=status,
            face_registration_status=face_registration_status,
            search=search,
            skip=skip,
            limit=limit,
        )

    def update_worker(self, db: Session, worker_id: int, data: WorkerUpdateRequest) -> Worker:
        """Cập nhật thông tin công nhân. Khóa công nhân KHÔNG xóa dữ liệu sinh trắc học."""
        worker = self.get_worker(db, worker_id)
        update_data = {}
        allow_none = set()

        if data.full_name is not None:
            fn = data.full_name.strip()
            if not fn:
                raise HTTPException(status_code=400, detail="Họ tên không được để trống.")
            update_data["full_name"] = fn
        if data.date_of_birth is not None:
            self._validate_age(data.date_of_birth)
            update_data["date_of_birth"] = data.date_of_birth
        if data.gender is not None:
            update_data["gender"] = data.gender or None
            allow_none.add("gender")
        if data.phone is not None:
            if data.phone and not self._validate_phone(data.phone):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Số điện thoại không hợp lệ."
                )
            update_data["phone"] = data.phone.strip() if data.phone else None
            allow_none.add("phone")

        if data.department is not None or data.work_area is not None:
            dept_chk = data.department if data.department is not None else worker.department
            area_chk = data.work_area if data.work_area is not None else worker.work_area
            v_dept, v_area = self._validate_department_and_area(db, dept_chk, area_chk)
            if data.department is not None:
                update_data["department"] = v_dept
                allow_none.add("department")
            if data.work_area is not None:
                update_data["work_area"] = v_area
                allow_none.add("work_area")

        if data.position is not None:
            update_data["position"] = data.position.strip() if data.position.strip() else None
            allow_none.add("position")
        if data.hire_date is not None:
            update_data["hire_date"] = data.hire_date
        if data.status is not None:
            st_val = data.status.strip().upper()
            if st_val not in VALID_WORKER_STATUSES:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Trạng thái công nhân không hợp lệ.",
                )
            update_data["status"] = st_val

        if data.face_image_base64 and data.face_image_base64.strip():
            face_image_path = self._save_face_image(worker.worker_code, data.face_image_base64)
            update_data["face_image"] = face_image_path

        worker = worker_repository.update(db, worker, update_data, allow_none_keys=allow_none)
        logger.info(f"[WorkerService] Đã cập nhật công nhân ID={worker_id}")
        return worker

    def _evaluate_frame_quality(self, image_bytes: bytes) -> Tuple[int, int, float, float, bool, str]:
        """Kiểm tra chất lượng ảnh thực tế bằng OpenCV (kích thước, độ nét Laplacian, độ sáng)."""
        arr = np.frombuffer(image_bytes, dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img is None:
            return 0, 0, 0.0, 0.0, False, "Không thể giải mã khung hình OpenCV."

        h, w = img.shape[:2]
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        blur_score = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        brightness = float(gray.mean())

        if w < self.MIN_FACE_FRAME_WIDTH or h < self.MIN_FACE_FRAME_HEIGHT:
            return (
                w, h, blur_score, brightness, False,
                f"Độ phân giải quá thấp ({w}x{h}), yêu cầu tối thiểu {self.MIN_FACE_FRAME_WIDTH}x{self.MIN_FACE_FRAME_HEIGHT}."
            )
        if brightness < self.MIN_BRIGHTNESS:
            return w, h, blur_score, brightness, False, f"Ảnh quá tối (độ sáng {brightness:.1f} < {self.MIN_BRIGHTNESS})."
        if brightness > self.MAX_BRIGHTNESS:
            return w, h, blur_score, brightness, False, f"Ảnh bị chói sáng (độ sáng {brightness:.1f} > {self.MAX_BRIGHTNESS})."
        if blur_score < self.MIN_BLUR_VARIANCE and float(gray.std()) > 5.0:
            return w, h, blur_score, brightness, False, f"Ảnh bị mờ (blur={blur_score:.1f} < {self.MIN_BLUR_VARIANCE})."

        return w, h, blur_score, brightness, True, "Đạt chất lượng thu thập frame."

    def prepare_face_registration(
        self,
        db: Session,
        worker: Worker,
        frames: List[FacePoseFrameInput],
        is_re_register: bool = False,
    ) -> FaceRegistrationPrepareResponse:
        """
        Thu thập frame, đánh giá chất lượng bằng OpenCV, rồi chạy ArcFace thật.

        Luồng:
          1. Kiểm tra đủ 3 góc (FRONT/LEFT/RIGHT).
          2. Đánh giá chất lượng từng frame bằng OpenCV (blur, brightness, resolution).
          3. Nếu tất cả đạt → gọi ArcFaceService.register() để:
             a. Align + embed từng góc bằng ArcFace ONNX thật.
             b. Tính embedding đại diện (weighted mean, L2-normalised).
             c. Lưu vào bảng face_embeddings.
             d. Cập nhật workers.face_embedding + face_registration_status = REGISTERED.
          4. Nếu ArcFace chưa có weights → trạng thái WAITING_FOR_MODEL.
          5. Dữ liệu sinh trắc học cũ được bảo toàn nếu re-register thất bại.
        """
        from backend.app.services.arcface_service import arcface_service  # lazy import

        has_existing_biometrics = (
            bool(worker.face_embedding) or worker.face_registration_status == "REGISTERED"
        )

        # ── Bước 1: kiểm tra đủ góc ──────────────────────────────
        poses_received = {f.pose_type.strip().upper() for f in frames}
        missing_poses = [p for p in VALID_POSE_TYPES if p not in poses_received]
        if missing_poses:
            if not has_existing_biometrics:
                worker_repository.update(db, worker, {
                    "face_registration_status": "REGISTRATION_FAILED",
                    "face_registration_notes": f"Thiếu góc chụp bắt buộc: {', '.join(missing_poses)}.",
                })
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cần đủ 3 góc (FRONT, LEFT, RIGHT). Đang thiếu: {', '.join(missing_poses)}.",
            )

        # ── Bước 2: đánh giá chất lượng OpenCV từng frame ────────
        pose_results: List[FacePoseQualityResult] = []
        accepted_paths: dict = {}
        all_accepted = True

        for item in frames:
            pose = item.pose_type.strip().upper()
            if pose not in VALID_POSE_TYPES:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Tư thế '{pose}' không hợp lệ. Chỉ chấp nhận FRONT, LEFT, RIGHT.",
                )
            image_bytes = self._decode_image_bytes(item.image_base64)
            w, h, blur_score, brightness, ok_q, q_msg = self._evaluate_frame_quality(image_bytes)
            saved_path = None
            if ok_q:
                saved_path = self._save_face_image(
                    worker.worker_code,
                    item.image_base64,
                    subfolder=os.path.join("prep", worker.worker_code),
                    prefix=f"prep_{pose.lower()}",
                )
                accepted_paths[pose] = saved_path
            else:
                all_accepted = False

            pose_results.append(FacePoseQualityResult(
                pose_type=pose,
                accepted=ok_q,
                width=w, height=h,
                blur_score=round(blur_score, 2),
                brightness=round(brightness, 2),
                saved_path=saved_path,
                message=q_msg,
            ))

        # Nếu có frame không đạt chất lượng → dừng sớm
        if not all_accepted:
            notes = "Một hoặc nhiều góc ảnh không đạt chất lượng. Dữ liệu cũ (nếu có) vẫn được giữ nguyên."
            if not has_existing_biometrics:
                worker_repository.update(db, worker, {
                    "face_registration_status": "REGISTRATION_FAILED",
                    "face_registration_notes": notes,
                })
            else:
                worker_repository.update(db, worker, {
                    "face_registration_notes": f"[Đăng ký lại thất bại] {notes}",
                })
            return FaceRegistrationPrepareResponse(
                success=False,
                worker_id=worker.id,
                worker_code=worker.worker_code,
                face_registration_status=worker.face_registration_status,
                arcface_integrated=False,
                is_re_register=is_re_register,
                preserved_existing_biometrics=True,
                message="Thu thập frame chưa đạt chất lượng. Vui lòng chụp lại ở nơi đủ ánh sáng.",
                pose_results=pose_results,
            )

        # ── Bước 3: gọi ArcFace thật ─────────────────────────────
        # Chuẩn bị danh sách frames cho arcface_service (image_bytes + keypoints5)
        arcface_frames = []
        for item in frames:
            pose = item.pose_type.strip().upper()
            image_bytes = self._decode_image_bytes(item.image_base64)
            # keypoints5: lấy từ item nếu có, không thì None (sẽ dùng resize fallback)
            kps = getattr(item, "keypoints5", None)
            arcface_frames.append({
                "pose_type": pose,
                "image_bytes": image_bytes,
                "keypoints5": kps,
            })

        arc_result = arcface_service.register(
            db=db,
            worker=worker,
            frames=arcface_frames,
            is_re_register=is_re_register,
        )

        # Cập nhật ảnh đại diện hồ sơ nếu chưa có
        if arc_result.success and not worker.face_image and "FRONT" in accepted_paths:
            worker_repository.update(db, worker, {"face_image": accepted_paths["FRONT"]})

        return FaceRegistrationPrepareResponse(
            success=arc_result.success,
            worker_id=worker.id,
            worker_code=worker.worker_code,
            face_registration_status=arc_result.face_registration_status,
            arcface_integrated=arc_result.arcface_integrated,
            is_re_register=is_re_register,
            preserved_existing_biometrics=has_existing_biometrics,
            message=arc_result.message,
            pose_results=pose_results,
        )

    def cancel_face_registration(self, db: Session, worker: Worker) -> Worker:
        """Hủy phiên chuẩn bị đăng ký khuôn mặt; nếu đã có embedding hoạt động thì giữ REGISTERED."""
        has_active_embedding = bool(worker.face_embedding)
        next_status = "REGISTERED" if has_active_embedding else "NOT_REGISTERED"
        note = (
            "Đã hủy phiên đăng ký lại; giữ nguyên embedding đang hoạt động."
            if has_active_embedding
            else "Đã hủy phiên chuẩn bị đăng ký khuôn mặt."
        )
        return worker_repository.update(
            db,
            worker,
            {"face_registration_status": next_status, "face_registration_notes": note},
        )

    def delete_worker(self, db: Session, worker_id: int) -> None:
        """Xóa công nhân."""
        worker = self.get_worker(db, worker_id)
        worker_repository.delete(db, worker)
        logger.info(f"[WorkerService] Đã xóa công nhân ID={worker_id}, code={worker.worker_code}")


worker_service = WorkerService()
