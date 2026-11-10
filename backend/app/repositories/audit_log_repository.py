from datetime import datetime, UTC
from typing import Optional, List, Tuple
from sqlalchemy.orm import Session

from backend.app.models.audit_log import AuditLog


class AuditLogRepository:
    """Data access layer cho bảng audit_logs."""

    @staticmethod
    def log(
        db: Session,
        username: str,
        role: str,
        action: str,
        user_id: Optional[int] = None,
        target_type: Optional[str] = None,
        target_id: Optional[str] = None,
        details: Optional[str] = None,
        ip_address: Optional[str] = None,
    ) -> AuditLog:
        record = AuditLog(
            user_id=user_id,
            username=username,
            role=role,
            action=action,
            target_type=target_type,
            target_id=target_id,
            details=details,
            ip_address=ip_address,
            created_at=datetime.now(UTC),
        )
        db.add(record)
        db.commit()
        db.refresh(record)
        return record

    @staticmethod
    def get_logs(
        db: Session,
        action: Optional[str] = None,
        role: Optional[str] = None,
        skip: int = 0,
        limit: int = 100,
    ) -> Tuple[List[AuditLog], int]:
        query = db.query(AuditLog)
        if action:
            query = query.filter(AuditLog.action.ilike(f"%{action}%"))
        if role:
            query = query.filter(AuditLog.role == role)
        total = query.count()
        logs = query.order_by(AuditLog.created_at.desc()).offset(skip).limit(limit).all()
        return logs, total


audit_log_repository = AuditLogRepository()

