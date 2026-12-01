from datetime import date, datetime, time, timedelta
from typing import Optional, List, Tuple, Dict, Any

from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from backend.app.models.attendance import Attendance
from backend.app.models.attendance_check import AttendanceCheck
from backend.app.models.worker import Worker


class AttendanceRepository:
    """Data access layer cho bảng attendance và attendance_checks."""

    @staticmethod
    def _apply_department_filter(query, department: Optional[str]):
        if department and department.strip().upper() != "ALL":
            query = query.filter(func.lower(func.trim(Worker.department)) == department.strip().lower())
        return query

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
    def update_check_in(db: Session, attendance: Attendance, check_in: datetime, status: str = "PRESENT") -> Attendance:
        """Cập nhật giờ vào ca."""
        attendance.check_in = check_in
        attendance.status = status
        attendance.updated_at = datetime.now()
        db.commit()
        db.refresh(attendance)
        return attendance

    @staticmethod
    def update_check_out(db: Session, attendance: Attendance, check_out: datetime) -> Attendance:
        """Cập nhật giờ ra ca."""
        attendance.check_out = check_out
        attendance.updated_at = datetime.now()
        db.commit()
        db.refresh(attendance)
        return attendance

    @classmethod
    def get_by_date(
        cls,
        db: Session,
        work_date: date,
        department: Optional[str] = None,
        skip: int = 0,
        limit: int = 200,
    ) -> Tuple[List[Attendance], int]:
        """Lấy danh sách chấm công theo ngày, kèm thông tin worker."""
        query = (
            db.query(Attendance)
            .join(Worker, Attendance.worker_id == Worker.id)
            .options(joinedload(Attendance.checks), joinedload(Attendance.worker))
            .filter(Attendance.work_date == work_date)
        )
        query = cls._apply_department_filter(query, department)

        total = query.count()
        records = (
            query.order_by(Attendance.check_in.is_(None).asc(), Attendance.check_in.desc(), Attendance.id.desc())
            .offset(skip)
            .limit(limit)
            .all()
        )
        return records, total

    @classmethod
    def get_range(
        cls,
        db: Session,
        from_date: date,
        to_date: date,
        worker_id: Optional[int] = None,
        department: Optional[str] = None,
        work_area: Optional[str] = None,
        status: Optional[str] = None,
        search: Optional[str] = None,
        skip: int = 0,
        limit: int = 200,
    ) -> Tuple[List[Attendance], int]:
        """Lấy lịch sử chấm công theo khoảng ngày, lọc theo worker, bộ phận, khu vực, trạng thái."""
        query = (
            db.query(Attendance)
            .join(Worker, Attendance.worker_id == Worker.id)
            .options(joinedload(Attendance.checks), joinedload(Attendance.worker))
            .filter(
                Attendance.work_date >= from_date,
                Attendance.work_date <= to_date,
            )
        )
        if worker_id:
            query = query.filter(Attendance.worker_id == worker_id)
        query = cls._apply_department_filter(query, department)
        if work_area and work_area.strip().upper() != "ALL":
            query = query.filter(func.lower(func.trim(Worker.work_area)) == work_area.strip().lower())
        if status and status.strip().upper() != "ALL":
            query = query.filter(Attendance.status == status.strip().upper())
        if search and search.strip():
            pattern = f"%{search.strip()}%"
            query = query.filter(
                (Worker.worker_code.ilike(pattern)) |
                (Worker.full_name.ilike(pattern))
            )

        total = query.count()
        records = (
            query.order_by(
                Attendance.work_date.desc(),
                Attendance.check_in.is_(None).asc(),
                Attendance.check_in.desc(),
                Attendance.id.desc(),
            )
            .offset(skip)
            .limit(limit)
            .all()
        )
        return records, total

    @classmethod
    def count_today_check_in(cls, db: Session, today: date, department: Optional[str] = None) -> int:
        """Đếm số lượt vào ca hôm nay."""
        query = (
            db.query(Attendance)
            .join(Worker, Attendance.worker_id == Worker.id)
            .filter(Attendance.work_date == today, Attendance.check_in.isnot(None))
        )
        query = cls._apply_department_filter(query, department)
        return query.count()

    @classmethod
    def count_today_check_out(cls, db: Session, today: date, department: Optional[str] = None) -> int:
        """Đếm số lượt ra ca hôm nay."""
        query = (
            db.query(Attendance)
            .join(Worker, Attendance.worker_id == Worker.id)
            .filter(Attendance.work_date == today, Attendance.check_out.isnot(None))
        )
        query = cls._apply_department_filter(query, department)
        return query.count()

    @classmethod
    def count_status_by_date(
        cls,
        db: Session,
        from_date: date,
        to_date: date,
        status: str,
        department: Optional[str] = None,
    ) -> int:
        query = (
            db.query(Attendance)
            .join(Worker, Attendance.worker_id == Worker.id)
            .filter(
                Attendance.work_date >= from_date,
                Attendance.work_date <= to_date,
                Attendance.status == status,
            )
        )
        query = cls._apply_department_filter(query, department)
        return query.count()

    @classmethod
    def get_unmarked_workers(
        cls,
        db: Session,
        today: date,
        department: Optional[str] = None,
    ) -> List[Worker]:
        """Lấy danh sách các công nhân ACTIVE chưa thực hiện CHECK IN trong ngày hôm nay."""
        subquery = (
            db.query(Attendance.worker_id)
            .filter(Attendance.work_date == today, Attendance.check_in.isnot(None))
            .subquery()
        )
        query = db.query(Worker).filter(
            Worker.status == "ACTIVE",
            Worker.id.notin_(subquery),
        )
        query = cls._apply_department_filter(query, department)
        return query.order_by(Worker.worker_code.asc()).all()

    @classmethod
    def get_late_workers(
        cls,
        db: Session,
        today: date,
        work_start_time: str = "08:00",
        grace_minutes: int = 15,
        department: Optional[str] = None,
    ) -> List[Attendance]:
        """Lấy danh sách các công nhân đi trễ hôm nay."""
        try:
            sh, sm = map(int, work_start_time.split(":"))
            threshold_time = datetime.combine(today, time(sh, sm)) + timedelta(minutes=grace_minutes)
        except Exception:
            threshold_time = datetime.combine(today, time(8, 15))

        query = (
            db.query(Attendance)
            .join(Worker, Attendance.worker_id == Worker.id)
            .options(joinedload(Attendance.worker))
            .filter(
                Attendance.work_date == today,
                Attendance.check_in.isnot(None),
                Attendance.check_in > threshold_time,
            )
        )
        query = cls._apply_department_filter(query, department)
        return query.order_by(Attendance.check_in.asc()).all()

    # ──────────────────────────────────
    # ATTENDANCE CHECKS (PPE & FACE LOGS)
    # ──────────────────────────────────

    @staticmethod
    def create_check(
        db: Session,
        attendance_id: int,
        action_type: str,
        result: str,
        helmet_detected: Optional[bool] = None,
        vest_detected: Optional[bool] = None,
        helmet_status: Optional[str] = None,
        vest_status: Optional[str] = None,
        ppe_confidence: Optional[float] = None,
        face_similarity: Optional[float] = None,
        liveness_score: Optional[float] = None,
        face_status: Optional[str] = None,
        failure_reason: Optional[str] = None,
        work_area: Optional[str] = None,
        image_path: Optional[str] = None,
    ) -> AttendanceCheck:
        """Tạo bản ghi chi tiết một lần quét chấm công (kể cả PASS/FAIL/UNKNOWN)."""
        check = AttendanceCheck(
            attendance_id=attendance_id,
            action_type=action_type,
            result=result,
            helmet_detected=helmet_detected,
            vest_detected=vest_detected,
            helmet_status=helmet_status,
            vest_status=vest_status,
            ppe_confidence=ppe_confidence,
            face_similarity=face_similarity,
            liveness_score=liveness_score,
            face_status=face_status,
            failure_reason=failure_reason,
            work_area=work_area,
            image_path=image_path,
        )
        db.add(check)
        db.commit()
        db.refresh(check)
        return check

    @classmethod
    def count_ppe_result_today(
        cls,
        db: Session,
        today: date,
        result: str,
        department: Optional[str] = None,
    ) -> int:
        """Đếm số lần quét với kết quả PPE cụ thể hôm nay."""
        query = (
            db.query(AttendanceCheck)
            .join(Attendance, AttendanceCheck.attendance_id == Attendance.id)
            .join(Worker, Attendance.worker_id == Worker.id)
            .filter(
                Attendance.work_date == today,
                AttendanceCheck.result == result,
            )
        )
        query = cls._apply_department_filter(query, department)
        return query.count()

    @classmethod
    def count_ppe_results_range(
        cls,
        db: Session,
        from_date: date,
        to_date: date,
        department: Optional[str] = None,
    ) -> Dict[str, int]:
        """Đếm số lượng PASS, FAIL, UNKNOWN trong khoảng ngày."""
        query = (
            db.query(AttendanceCheck.result, func.count(AttendanceCheck.id))
            .join(Attendance, AttendanceCheck.attendance_id == Attendance.id)
            .join(Worker, Attendance.worker_id == Worker.id)
            .filter(
                Attendance.work_date >= from_date,
                Attendance.work_date <= to_date,
            )
        )
        query = cls._apply_department_filter(query, department)
        rows = query.group_by(AttendanceCheck.result).all()
        counts = {"PASS": 0, "FAIL": 0, "UNKNOWN": 0}
        for res, cnt in rows:
            key = (res or "UNKNOWN").upper()
            counts[key] = counts.get(key, 0) + int(cnt)
        return counts

    @classmethod
    def get_ppe_checks(
        cls,
        db: Session,
        from_date: date,
        to_date: date,
        result: Optional[str] = None,
        helmet_status: Optional[str] = None,
        vest_status: Optional[str] = None,
        department: Optional[str] = None,
        work_area: Optional[str] = None,
        search: Optional[str] = None,
        skip: int = 0,
        limit: int = 100,
    ) -> Tuple[List[Tuple[AttendanceCheck, Attendance, Worker]], int]:
        """Truy vấn chi tiết lịch sử kiểm tra PPE & nhận diện khuôn mặt."""
        query = (
            db.query(AttendanceCheck, Attendance, Worker)
            .join(Attendance, AttendanceCheck.attendance_id == Attendance.id)
            .join(Worker, Attendance.worker_id == Worker.id)
            .filter(
                Attendance.work_date >= from_date,
                Attendance.work_date <= to_date,
            )
        )
        query = cls._apply_department_filter(query, department)
        if result and result.strip().upper() != "ALL":
            query = query.filter(AttendanceCheck.result == result.strip().upper())
        if helmet_status and helmet_status.strip().upper() != "ALL":
            query = query.filter(AttendanceCheck.helmet_status == helmet_status.strip().upper())
        if vest_status and vest_status.strip().upper() != "ALL":
            query = query.filter(AttendanceCheck.vest_status == vest_status.strip().upper())
        if work_area and work_area.strip().upper() != "ALL":
            area_val = work_area.strip().lower()
            query = query.filter(
                (func.lower(func.trim(AttendanceCheck.work_area)) == area_val) |
                (func.lower(func.trim(Worker.work_area)) == area_val)
            )
        if search and search.strip():
            pattern = f"%{search.strip()}%"
            query = query.filter(
                (Worker.worker_code.ilike(pattern)) |
                (Worker.full_name.ilike(pattern))
            )

        total = query.count()
        items = query.order_by(AttendanceCheck.created_at.desc(), AttendanceCheck.id.desc()).offset(skip).limit(limit).all()
        return items, total

    @classmethod
    def get_report_rows(
        cls,
        db: Session,
        from_date: date,
        to_date: date,
        group_by: str = "day",
        department: Optional[str] = None,
        work_area: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Tổng hợp báo cáo chấm công & PPE theo day / week / month / department / work_area."""
        att_query = (
            db.query(Attendance, Worker)
            .join(Worker, Attendance.worker_id == Worker.id)
            .options(joinedload(Attendance.checks))
            .filter(
                Attendance.work_date >= from_date,
                Attendance.work_date <= to_date,
            )
        )
        att_query = cls._apply_department_filter(att_query, department)
        if work_area and work_area.strip().upper() != "ALL":
            att_query = att_query.filter(func.lower(func.trim(Worker.work_area)) == work_area.strip().lower())

        records = att_query.all()
        buckets: Dict[str, Dict[str, int]] = {}

        def _group_label(att: Attendance, w: Worker) -> str:
            if group_by == "week":
                iso = att.work_date.isocalendar()
                return f"{iso.year}-W{iso.week:02d}"
            if group_by == "month":
                return att.work_date.strftime("%Y-%m")
            if group_by == "department":
                return (w.department or "Chưa phân công").strip()
            if group_by == "work_area":
                return (w.work_area or "Chưa phân công").strip()
            return att.work_date.strftime("%Y-%m-%d")

        for att, w in records:
            key = _group_label(att, w)
            if key not in buckets:
                buckets[key] = {
                    "total_records": 0,
                    "check_in_count": 0,
                    "check_out_count": 0,
                    "on_time_count": 0,
                    "late_count": 0,
                    "failed_count": 0,
                    "ppe_pass_count": 0,
                    "ppe_fail_count": 0,
                    "ppe_unknown_count": 0,
                }
            b = buckets[key]
            b["total_records"] += 1
            if att.check_in is not None:
                b["check_in_count"] += 1
                if att.status == "LATE":
                    b["late_count"] += 1
                else:
                    b["on_time_count"] += 1
            else:
                b["failed_count"] += 1
            if att.check_out is not None:
                b["check_out_count"] += 1

            for chk in (att.checks or []):
                res = (chk.result or "UNKNOWN").upper()
                if res == "PASS":
                    b["ppe_pass_count"] += 1
                elif res == "FAIL":
                    b["ppe_fail_count"] += 1
                else:
                    b["ppe_unknown_count"] += 1

        rows: List[Dict[str, Any]] = []
        for k in sorted(buckets.keys(), reverse=(group_by in ("day", "week", "month"))):
            b = buckets[k]
            total_ppe = b["ppe_pass_count"] + b["ppe_fail_count"] + b["ppe_unknown_count"]
            pass_rate = round((b["ppe_pass_count"] / total_ppe * 100), 1) if total_ppe > 0 else 0.0
            rows.append({"group_key": k, **b, "ppe_pass_rate": pass_rate})
        return rows


attendance_repository = AttendanceRepository()
