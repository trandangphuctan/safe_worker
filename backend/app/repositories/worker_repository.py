from typing import Optional, List, Tuple
from sqlalchemy.orm import Session

from backend.app.models.worker import Worker


class WorkerRepository:
    """Data access layer for Worker entity."""

    @staticmethod
    def get_by_worker_code(db: Session, worker_code: str) -> Optional[Worker]:
        """Tìm công nhân theo mã công nhân."""
        return db.query(Worker).filter(Worker.worker_code == worker_code).first()

    @staticmethod
    def get_by_id(db: Session, worker_id: int) -> Optional[Worker]:
        """Tìm công nhân theo ID."""
        return db.query(Worker).filter(Worker.id == worker_id).first()

    @staticmethod
    def get_all(
        db: Session,
        department: Optional[str] = None,
        status: Optional[str] = None,
        skip: int = 0,
        limit: int = 100,
    ) -> Tuple[List[Worker], int]:
        """Lấy danh sách công nhân, hỗ trợ phân quyền bộ phận và phân trang."""
        query = db.query(Worker)
        if department and department != "ALL":
            query = query.filter(Worker.department.ilike(f"%{department}%"))
        if status:
            query = query.filter(Worker.status == status)

        total = query.count()
        workers = query.order_by(Worker.created_at.desc()).offset(skip).limit(limit).all()
        return workers, total

    @staticmethod
    def count(db: Session, department: Optional[str] = None, status: Optional[str] = None) -> int:
        """Đếm tổng số công nhân."""
        query = db.query(Worker)
        if department and department != "ALL":
            query = query.filter(Worker.department.ilike(f"%{department}%"))
        if status:
            query = query.filter(Worker.status == status)
        return query.count()

    @staticmethod
    def create(db: Session, **kwargs) -> Worker:
        """Tạo bản ghi công nhân mới."""
        worker = Worker(**kwargs)
        db.add(worker)
        db.commit()
        db.refresh(worker)
        return worker

    @staticmethod
    def update(db: Session, worker: Worker, update_data: dict) -> Worker:
        """Cập nhật thông tin công nhân."""
        for key, value in update_data.items():
            if value is not None:
                setattr(worker, key, value)
        db.commit()
        db.refresh(worker)
        return worker

    @staticmethod
    def delete(db: Session, worker: Worker) -> None:
        """Xóa bản ghi công nhân."""
        db.delete(worker)
        db.commit()

    @staticmethod
    def search(
        db: Session,
        keyword: str,
        department: Optional[str] = None,
        skip: int = 0,
        limit: int = 100,
    ) -> Tuple[List[Worker], int]:
        """Tìm kiếm công nhân theo mã hoặc tên."""
        pattern = f"%{keyword}%"
        query = db.query(Worker).filter(
            (Worker.worker_code.like(pattern)) |
            (Worker.full_name.like(pattern)) |
            (Worker.department.like(pattern))
        )
        if department and department != "ALL":
            query = query.filter(Worker.department.ilike(f"%{department}%"))
        total = query.count()
        results = query.order_by(Worker.created_at.desc()).offset(skip).limit(limit).all()
        return results, total


worker_repository = WorkerRepository()
