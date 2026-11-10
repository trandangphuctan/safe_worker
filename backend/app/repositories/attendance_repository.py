from datetime import date, datetime
from typing import Optional, List, Tuple

from sqlalchemy.orm import Session, joinedload

from backend.app.models.attendance import Attendance
from backend.app.models.attendance_check import AttendanceCheck
from backend.app.models.worker import Worker


class AttendanceRepository:
    """Data access layer cho bảng attendance và attendance_checks."""

    # ──────────────────────────────────
    # ATTENDANCE
    # ──────────────────────────────────

    @staticmethod
    def get_by_worker_and_date(db: Session, worker_id: int, work_date: date) -> Optional[Attendance]:
        """Lấy bản ghi chấm công của worker theo ngày."""
        return (
            db.query(Attendance)
            .filter(
                Attendance.worker_id == worker_id,
                Attendance.work_date == work_date
            )
            .first()
        )

    @staticmethod
    def get_by_id(db: Session, attendance_id: int) -> Optional[Attendance]:
        """Lấy bản ghi chấm công theo ID."""
        return db.query(Attendance).filter(Attendance.id == attendance_id).first()

    @staticmethod
    def create(
        db: Session,
        worker_id: int,
        work_date: date,
        check_in: Optional[datetime] = None,
        check_out: Optional[datetime] = None,
        status: str = "PRESENT",
    ) -> Attendance:
        """Tạo bản ghi chấm công mới."""
        record = Attendance(
            worker_id=worker_id,
            work_date=work_date,
            check_in=check_in,
            check_out=check_out,
            status=status,
        )
        db.add(record)
        db.commit()
        db.refresh(record)
        return record

    @staticmethod
    def update_check_in(db: Session, attendance: Attendance, check_in: datetime) -> Attendance:
        """Cập nhật giờ vào ca."""
        attendance.check_in = check_in
        attendance.updated_at = datetime.utcnow()
        db.commit()
        db.refresh(attendance)
        return attendance

    @staticmethod
    def update_check_out(db: Session, attendance: Attendance, check_out: datetime) -> Attendance:
        """Cập nhật giờ ra ca."""
        attendance.check_out = check_out
        attendance.updated_at = datetime.utcnow()
        db.commit()
        db.refresh(attendance)
        return attendance

    @staticmethod
    def get_by_date(
        db: Session,
        work_date: date,
        skip: int = 0,
        limit: int = 200,
    ) -> Tuple[List[Attendance], int]:
        """Lấy danh sách chấm công theo ngày, kèm thông tin worker."""
        query = (
            db.query(Attendance)
            .options(joinedload(Attendance.checks))
            .filter(Attendance.work_date == work_date)
            .order_by(Attendance.check_in.desc().nullslast())
        )
        total = query.count()
        records = query.offset(skip).limit(limit).all()
        return records, total

    @staticmethod
    def get_range(
        db: Session,
        from_date: date,
        to_date: date,
        worker_id: Optional[int] = None,
        department: Optional[str] = None,
        skip: int = 0,
        limit: int = 200,
    ) -> Tuple[List[Attendance], int]:
        """Lấy lịch sử chấm công theo khoảng ngày, lọc theo worker hoặc bộ phận."""
        query = (
            db.query(Attendance)
            .join(Worker, Attendance.worker_id == Worker.id)
            .options(joinedload(Attendance.checks))
            .filter(
                Attendance.work_date >= from_date,
                Attendance.work_date <= to_date,
            )
        )
        if worker_id:
            query = query.filter(Attendance.worker_id == worker_id)
        if department:
            query = query.filter(Worker.department.ilike(f"%{department}%"))

        query = query.order_by(Attendance.work_date.desc(), Attendance.check_in.desc().nullslast())
        total = query.count()
        records = query.offset(skip).limit(limit).all()
        return records, total

    @staticmethod
    def count_today_check_in(db: Session, today: date) -> int:
        """Đếm số lượt vào ca hôm nay."""
        return (
            db.query(Attendance)
            .filter(Attendance.work_date == today, Attendance.check_in.isnot(None))
            .count()
        )

    @staticmethod
    def count_today_check_out(db: Session, today: date) -> int:
        """Đếm số lượt ra ca hôm nay."""
        return (
            db.query(Attendance)
            .filter(Attendance.work_date == today, Attendance.check_out.isnot(None))
            .count()
        )

    # ──────────────────────────────────
    # ATTENDANCE CHECKS
    # ──────────────────────────────────

    @staticmethod
    def create_check(
        db: Session,
        attendance_id: int,
        action_type: str,
        result: str,
        helmet_detected: Optional[bool] = None,
        vest_detected: Optional[bool] = None,
        ppe_confidence: Optional[float] = None,
        face_similarity: Optional[float] = None,
        liveness_score: Optional[float] = None,
        image_path: Optional[str] = None,
    ) -> AttendanceCheck:
        """Tạo bản ghi chi tiết một lần chấm công."""
        check = AttendanceCheck(
            attendance_id=attendance_id,
            action_type=action_type,
            result=result,
            helmet_detected=helmet_detected,
            vest_detected=vest_detected,
            ppe_confidence=ppe_confidence,
            face_similarity=face_similarity,
            liveness_score=liveness_score,
            image_path=image_path,
        )
        db.add(check)
        db.commit()
        db.refresh(check)
        return check

    @staticmethod
    def count_ppe_result_today(db: Session, today: date, result: str) -> int:
        """Đếm số lần chấm công với kết quả PPE cụ thể hôm nay."""
        return (
            db.query(AttendanceCheck)
            .join(Attendance, AttendanceCheck.attendance_id == Attendance.id)
            .filter(
                Attendance.work_date == today,
                AttendanceCheck.result == result,
            )
            .count()
        )


attendance_repository = AttendanceRepository()
