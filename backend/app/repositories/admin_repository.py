from typing import Optional, List, Tuple
from sqlalchemy.orm import Session

from backend.app.models.admin import Admin


class AdminRepository:
    """Data access layer for Admin / HR user entities."""

    @staticmethod
    def get_by_username(db: Session, username: str) -> Optional[Admin]:
        """Fetch an admin/hr by unique username."""
        return db.query(Admin).filter(Admin.username == username).first()

    @staticmethod
    def get_by_id(db: Session, admin_id: int) -> Optional[Admin]:
        """Fetch an admin/hr by primary key ID."""
        return db.query(Admin).filter(Admin.id == admin_id).first()

    @staticmethod
    def create(
        db: Session,
        username: str,
        password_hash: str,
        full_name: str,
        role: str = "HR",
        status: str = "ACTIVE",
        department_scope: str = "ALL",
        email: Optional[str] = None,
        phone: Optional[str] = None,
    ) -> Admin:
        """Create and persist a new admin/hr record."""
        admin = Admin(
            username=username,
            password_hash=password_hash,
            full_name=full_name,
            role=role,
            status=status,
            department_scope=department_scope,
            email=email,
            phone=phone,
        )
        db.add(admin)
        db.commit()
        db.refresh(admin)
        return admin

    @staticmethod
    def update(
        db: Session,
        admin: Admin,
        full_name: Optional[str] = None,
        role: Optional[str] = None,
        status: Optional[str] = None,
        department_scope: Optional[str] = None,
        email: Optional[str] = None,
        phone: Optional[str] = None,
        password_hash: Optional[str] = None,
    ) -> Admin:
        """Update admin/hr details."""
        if full_name is not None:
            admin.full_name = full_name
        if role is not None:
            admin.role = role
        if status is not None:
            admin.status = status
        if department_scope is not None:
            admin.department_scope = department_scope
        if email is not None:
            admin.email = email
        if phone is not None:
            admin.phone = phone
        if password_hash is not None:
            admin.password_hash = password_hash
        db.commit()
        db.refresh(admin)
        return admin

    @staticmethod
    def delete(db: Session, admin: Admin) -> None:
        """Delete an admin/hr record."""
        db.delete(admin)
        db.commit()

    @staticmethod
    def count(db: Session, role: Optional[str] = None) -> int:
        """Count total admin/hr records."""
        query = db.query(Admin)
        if role:
            query = query.filter(Admin.role == role)
        return query.count()

    @staticmethod
    def get_all(
        db: Session,
        role: Optional[str] = None,
        skip: int = 0,
        limit: int = 100,
    ) -> Tuple[List[Admin], int]:
        """Get list of admin/hr users with optional role filtering."""
        query = db.query(Admin)
        if role:
            query = query.filter(Admin.role == role)
        total = query.count()
        users = query.order_by(Admin.id.asc()).offset(skip).limit(limit).all()
        return users, total


admin_repository = AdminRepository()
