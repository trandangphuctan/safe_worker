from typing import Optional, List, Tuple
from sqlalchemy.orm import Session

from backend.app.models.work_area import WorkArea


class WorkAreaRepository:
    """Data access layer cho bảng work_areas."""

    @staticmethod
    def get_by_id(db: Session, area_id: int) -> Optional[WorkArea]:
        return db.query(WorkArea).filter(WorkArea.id == area_id).first()

    @staticmethod
    def get_by_code(db: Session, code: str) -> Optional[WorkArea]:
        return db.query(WorkArea).filter(WorkArea.code == code).first()

    @staticmethod
    def create(
        db: Session,
        code: str,
        name: str,
        risk_level: str = "MEDIUM",
        description: Optional[str] = None,
        status: str = "ACTIVE",
    ) -> WorkArea:
        area = WorkArea(
            code=code,
            name=name,
            risk_level=risk_level,
            description=description,
            status=status,
        )
        db.add(area)
        db.commit()
        db.refresh(area)
        return area

    @staticmethod
    def update(
        db: Session,
        area: WorkArea,
        name: Optional[str] = None,
        risk_level: Optional[str] = None,
        description: Optional[str] = None,
        status: Optional[str] = None,
    ) -> WorkArea:
        if name is not None:
            area.name = name
        if risk_level is not None:
            area.risk_level = risk_level
        if description is not None:
            area.description = description
        if status is not None:
            area.status = status
        db.commit()
        db.refresh(area)
        return area

    @staticmethod
    def delete(db: Session, area: WorkArea) -> None:
        db.delete(area)
        db.commit()

    @staticmethod
    def get_all(db: Session, skip: int = 0, limit: int = 100) -> Tuple[List[WorkArea], int]:
        query = db.query(WorkArea)
        total = query.count()
        areas = query.order_by(WorkArea.code.asc()).offset(skip).limit(limit).all()
        return areas, total


work_area_repository = WorkAreaRepository()

