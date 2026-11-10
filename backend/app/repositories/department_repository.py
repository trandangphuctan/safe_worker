from typing import Optional, List, Tuple
from sqlalchemy.orm import Session

from backend.app.models.department import Department


class DepartmentRepository:
    """Data access layer cho bảng departments."""

    @staticmethod
    def get_by_id(db: Session, dept_id: int) -> Optional[Department]:
        return db.query(Department).filter(Department.id == dept_id).first()

    @staticmethod
    def get_by_code(db: Session, code: str) -> Optional[Department]:
        return db.query(Department).filter(Department.code == code).first()

    @staticmethod
    def create(
        db: Session,
        code: str,
        name: str,
        manager_name: Optional[str] = None,
        description: Optional[str] = None,
        status: str = "ACTIVE",
    ) -> Department:
        dept = Department(
            code=code,
            name=name,
            manager_name=manager_name,
            description=description,
            status=status,
        )
        db.add(dept)
        db.commit()
        db.refresh(dept)
        return dept

    @staticmethod
    def update(
        db: Session,
        dept: Department,
        name: Optional[str] = None,
        manager_name: Optional[str] = None,
        description: Optional[str] = None,
        status: Optional[str] = None,
    ) -> Department:
        if name is not None:
            dept.name = name
        if manager_name is not None:
            dept.manager_name = manager_name
        if description is not None:
            dept.description = description
        if status is not None:
            dept.status = status
        db.commit()
        db.refresh(dept)
        return dept

    @staticmethod
    def delete(db: Session, dept: Department) -> None:
        db.delete(dept)
        db.commit()

    @staticmethod
    def get_all(db: Session, skip: int = 0, limit: int = 100) -> Tuple[List[Department], int]:
        query = db.query(Department)
        total = query.count()
        depts = query.order_by(Department.code.asc()).offset(skip).limit(limit).all()
        return depts, total


department_repository = DepartmentRepository()

