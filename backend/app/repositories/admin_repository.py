from typing import Optional, List
from sqlalchemy.orm import Session

from backend.app.models.admin import Admin


class AdminRepository:
    """Data access layer for Admin entity."""

    @staticmethod
    def get_by_username(db: Session, username: str) -> Optional[Admin]:
        """Fetch an admin by unique username."""
        return db.query(Admin).filter(Admin.username == username).first()

    @staticmethod
    def get_by_id(db: Session, admin_id: int) -> Optional[Admin]:
        """Fetch an admin by primary key ID."""
        return db.query(Admin).filter(Admin.id == admin_id).first()

    @staticmethod
    def create(db: Session, username: str, password_hash: str, full_name: str) -> Admin:
        """Create and persist a new admin record."""
        admin = Admin(
            username=username,
            password_hash=password_hash,
            full_name=full_name
        )
        db.add(admin)
        db.commit()
        db.refresh(admin)
        return admin

    @staticmethod
    def count(db: Session) -> int:
        """Count total admin records in the database."""
        return db.query(Admin).count()

    @staticmethod
    def get_all(db: Session, skip: int = 0, limit: int = 100) -> List[Admin]:
        """Get list of admins."""
        return db.query(Admin).offset(skip).limit(limit).all()


admin_repository = AdminRepository()
