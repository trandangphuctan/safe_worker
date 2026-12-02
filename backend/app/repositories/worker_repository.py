from typing import Optional, List, Tuple, Dict, Any
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.app.models.worker import Worker


class WorkerRepository:
    """Data access layer for Worker entity."""

    @staticmethod
    def _apply_department_filter(query, department: Optional[str]):
        if department and department.strip().upper() != "ALL":
            query = query.filter(func.lower(func.trim(Worker.department)) == department.strip().lower())
        return query

    @staticmethod
    def get_by_worker_code(db: Session, worker_code: str) -> Optional[Worker]:
        """Tìm công nhân theo mã công nhân."""
        return db.query(Worker).filter(Worker.worker_code == worker_code).first()

    @staticmethod
    def get_by_id(db: Session, worker_id: int) -> Optional[Worker]:
        """Tìm công nhân theo ID."""
        return db.query(Worker).filter(Worker.id == worker_id).first()

    @classmethod
    def get_all(
        cls,
        db: Session,
        department: Optional[str] = None,
        work_area: Optional[str] = None,
        status: Optional[str] = None,
        face_registration_status: Optional[str] = None,
        search: Optional[str] = None,
        skip: int = 0,
        limit: int = 100,
    ) -> Tuple[List[Worker], int]:
        """Lấy danh sách công nhân, hỗ trợ tìm kiếm, lọc đa tiêu chí, phân quyền bộ phận và phân trang."""
        query = db.query(Worker)
        query = cls._apply_department_filter(query, department)

        if work_area and work_area.strip().upper() != "ALL":
            query = query.filter(func.lower(func.trim(Worker.work_area)) == work_area.strip().lower())
        if status and status.strip().upper() != "ALL":
            query = query.filter(Worker.status == status.strip().upper())
        if face_registration_status and face_registration_status.strip().upper() != "ALL":
            query = query.filter(Worker.face_registration_status == face_registration_status.strip().upper())
        if search and search.strip():
            pattern = f"%{search.strip()}%"
            query = query.filter(
                (Worker.worker_code.ilike(pattern)) |
                (Worker.full_name.ilike(pattern))
            )

        total = query.count()
        workers = query.order_by(Worker.created_at.desc(), Worker.id.desc()).offset(skip).limit(limit).all()
        return workers, total

    @classmethod
    def count(
        cls,
        db: Session,
        department: Optional[str] = None,
        status: Optional[str] = None,
        face_registration_status: Optional[str] = None,
    ) -> int:
        """Đếm tổng số công nhân."""
        query = db.query(Worker)
        query = cls._apply_department_filter(query, department)
        if status:
            query = query.filter(Worker.status == status)
        if face_registration_status:
            query = query.filter(Worker.face_registration_status == face_registration_status)
        return query.count()

    @classmethod
    def get_hr_summary(cls, db: Session, department: Optional[str] = None) -> Dict[str, Any]:
        """Thống kê nhân sự & trạng thái đăng ký khuôn mặt theo scope thực tế từ DB."""
        base = cls._apply_department_filter(db.query(Worker), department)
        workers = base.all()

        total_workers = len(workers)
        active_workers = sum(1 for w in workers if w.status == "ACTIVE")
        inactive_workers = sum(1 for w in workers if w.status != "ACTIVE")
        face_not_registered = sum(1 for w in workers if (w.face_registration_status or "NOT_REGISTERED") == "NOT_REGISTERED")
        # Bao gồm cả trạng thái legacy REGISTERING và các trạng thái của luồng quét 3D v2.1
        _in_progress = ("REGISTERING", "SCANNING", "SCAN_COMPLETED", "PROCESSING", "WAITING_FOR_MODEL")
        face_registering = sum(1 for w in workers if w.face_registration_status in _in_progress)
        face_registered = sum(1 for w in workers if w.face_registration_status == "REGISTERED")
        face_registration_failed = sum(1 for w in workers if w.face_registration_status == "REGISTRATION_FAILED")

        dept_map: Dict[str, int] = {}
        area_map: Dict[str, int] = {}
        for w in workers:
            d_key = (w.department or "Chưa phân công").strip()
            a_key = (w.work_area or "Chưa phân công").strip()
            dept_map[d_key] = dept_map.get(d_key, 0) + 1
            area_map[a_key] = area_map.get(a_key, 0) + 1

        return {
            "total_workers": total_workers,
            "active_workers": active_workers,
            "inactive_workers": inactive_workers,
            "face_not_registered": face_not_registered,
            "face_registering": face_registering,
            "face_registered": face_registered,
            "face_registration_failed": face_registration_failed,
            "by_department": [{"department": k, "count": v} for k, v in sorted(dept_map.items())],
            "by_work_area": [{"work_area": k, "count": v} for k, v in sorted(area_map.items())],
        }

    @staticmethod
    def create(db: Session, **kwargs) -> Worker:
        """Tạo bản ghi công nhân mới."""
        worker = Worker(**kwargs)
        db.add(worker)
        db.commit()
        db.refresh(worker)
        return worker

    @staticmethod
    def update(db: Session, worker: Worker, update_data: dict, allow_none_keys: Optional[set] = None) -> Worker:
        """Cập nhật thông tin công nhân."""
        allow_none = allow_none_keys or set()
        for key, value in update_data.items():
            if value is not None or key in allow_none:
                setattr(worker, key, value)
        db.commit()
        db.refresh(worker)
        return worker

    @staticmethod
    def delete(db: Session, worker: Worker) -> None:
        """Xóa bản ghi công nhân."""
        db.delete(worker)
        db.commit()

    @classmethod
    def search(
        cls,
        db: Session,
        keyword: str,
        department: Optional[str] = None,
        skip: int = 0,
        limit: int = 100,
    ) -> Tuple[List[Worker], int]:
        """Tìm kiếm công nhân theo mã hoặc tên."""
        return cls.get_all(db, department=department, search=keyword, skip=skip, limit=limit)


worker_repository = WorkerRepository()
