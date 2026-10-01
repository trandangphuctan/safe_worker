from typing import Optional, List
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
    def get_all(db: Session, skip: int = 0, limit: int = 100) -> List[Worker]:
        """Lấy danh sách công nhân, sắp xếp theo thời gian tạo mới nhất."""
        return (
            db.query(Worker)
            .order_by(Worker.created_at.desc())
            .offset(skip)
            .limit(limit)
            .all()
        )

    @staticmethod
    def count(db: Session) -> int:
        """Đếm tổng số công nhân."""
        return db.query(Worker).count()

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
    def search(db: Session, keyword: str, skip: int = 0, limit: int = 100) -> List[Worker]:
        """Tìm kiếm công nhân theo mã hoặc tên."""
        pattern = f"%{keyword}%"
        return (
            db.query(Worker)
            .filter(
                (Worker.worker_code.like(pattern)) |
                (Worker.full_name.like(pattern))
            )
            .order_by(Worker.created_at.desc())
            .offset(skip)
            .limit(limit)
            .all()
        )


worker_repository = WorkerRepository()
