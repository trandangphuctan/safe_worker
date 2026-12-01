from datetime import datetime, date
from typing import Optional, List, Tuple
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from backend.app.models.gate_pass import GatePassRequest
from backend.app.models.worker import Worker


class GatePassRepository:
    """Data access layer cho bảng gate_pass_requests (yêu cầu ra ngoài)."""

    @staticmethod
    def get_by_id(db: Session, request_id: int) -> Optional[GatePassRequest]:
        return (
            db.query(GatePassRequest)
            .options(joinedload(GatePassRequest.worker), joinedload(GatePassRequest.approver))
            .filter(GatePassRequest.id == request_id)
            .first()
        )

    @staticmethod
    def create(
        db: Session,
        worker_id: int,
        expected_out_time: datetime,
        expected_in_time: datetime,
        reason: str,
        notes: Optional[str] = None,
    ) -> GatePassRequest:
        req = GatePassRequest(
            worker_id=worker_id,
            expected_out_time=expected_out_time,
            expected_in_time=expected_in_time,
            reason=reason,
            status="PENDING",
            notes=notes,
        )
        db.add(req)
        db.commit()
        db.refresh(req)
        return req

    @staticmethod
    def approve_or_reject(
        db: Session,
        req: GatePassRequest,
        approver_id: int,
        status: str,
        notes: Optional[str] = None,
    ) -> GatePassRequest:
        req.approver_id = approver_id
        req.status = status  # 'APPROVED' hoặc 'REJECTED'
        if notes:
            req.notes = f"{req.notes}\n[Ghi chú duyệt]: {notes}" if req.notes else notes
        req.updated_at = datetime.now()
        db.commit()
        db.refresh(req)
        return req

    @staticmethod
    def mark_outside(
        db: Session,
        req: GatePassRequest,
        actual_out_time: datetime,
        notes: Optional[str] = None,
    ) -> GatePassRequest:
        req.status = "OUTSIDE"
        req.actual_out_time = actual_out_time
        if notes:
            req.notes = f"{req.notes}\n[Ghi chú ra ngoài]: {notes}" if req.notes else notes
        req.updated_at = datetime.now()
        db.commit()
        db.refresh(req)
        return req

    @staticmethod
    def mark_returned(
        db: Session,
        req: GatePassRequest,
        actual_in_time: datetime,
        notes: Optional[str] = None,
    ) -> GatePassRequest:
        req.status = "RETURNED"
        req.actual_in_time = actual_in_time
        if notes:
            req.notes = f"{req.notes}\n[Ghi chú quay lại]: {notes}" if req.notes else notes
        req.updated_at = datetime.now()
        db.commit()
        db.refresh(req)
        return req

    @staticmethod
    def cancel(
        db: Session,
        req: GatePassRequest,
        notes: Optional[str] = None,
    ) -> GatePassRequest:
        req.status = "CANCELLED"
        if notes:
            req.notes = f"{req.notes}\n[Ghi chú hủy]: {notes}" if req.notes else notes
        req.updated_at = datetime.now()
        db.commit()
        db.refresh(req)
        return req

    @staticmethod
    def auto_update_overdue(db: Session) -> int:
        """Tự động chuyển các đơn APPROVED hoặc OUTSIDE quá expected_in_time thành OVERDUE."""
        now = datetime.now()
        overdue_items = (
            db.query(GatePassRequest)
            .filter(
                GatePassRequest.status.in_(["APPROVED", "OUTSIDE"]),
                GatePassRequest.expected_in_time < now,
            )
            .all()
        )
        count = 0
        for item in overdue_items:
            item.status = "OVERDUE"
            item.updated_at = now
            count += 1
        if count > 0:
            db.commit()
        return count

    @staticmethod
    def get_list(
        db: Session,
        status: Optional[str] = None,
        department: Optional[str] = None,
        worker_id: Optional[int] = None,
        work_date: Optional[date] = None,
        skip: int = 0,
        limit: int = 100,
    ) -> Tuple[List[GatePassRequest], int]:
        # Cập nhật overdue trước khi lấy danh sách
        GatePassRepository.auto_update_overdue(db)

        query = (
            db.query(GatePassRequest)
            .join(Worker, GatePassRequest.worker_id == Worker.id)
            .options(joinedload(GatePassRequest.worker), joinedload(GatePassRequest.approver))
        )
        if status:
            query = query.filter(GatePassRequest.status == status)
        if department and department.strip().upper() != "ALL":
            query = query.filter(func.lower(func.trim(Worker.department)) == department.strip().lower())
        if worker_id:
            query = query.filter(GatePassRequest.worker_id == worker_id)
        if work_date:
            # So sánh ngày expected_out_time
            query = query.filter(
                GatePassRequest.expected_out_time >= datetime.combine(work_date, datetime.min.time()),
                GatePassRequest.expected_out_time <= datetime.combine(work_date, datetime.max.time()),
            )

        total = query.count()
        requests = (
            query.order_by(GatePassRequest.created_at.desc())
            .offset(skip)
            .limit(limit)
            .all()
        )
        return requests, total

    @staticmethod
    def count_by_status(db: Session, status: str, department: Optional[str] = None) -> int:
        GatePassRepository.auto_update_overdue(db)
        query = db.query(GatePassRequest).join(Worker, GatePassRequest.worker_id == Worker.id)
        if status:
            query = query.filter(GatePassRequest.status == status)
        if department and department != "ALL":
            query = query.filter(Worker.department.ilike(f"%{department}%"))
        return query.count()


gate_pass_repository = GatePassRepository()

