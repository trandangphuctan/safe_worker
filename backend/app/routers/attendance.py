"""
Attendance Router - Chấm công và lịch sử chấm công Safe Worker.
QUY TẮC BẮT BUỘC:
- Hệ thống chỉ có 2 đợt trong ngày: CHECK IN và CHECK OUT.
- Giữ nguyên quy trình chấm công 2 đợt, không thêm đợt 3, 4 hoặc quét mặt giờ nghỉ trưa.
- Xử lý chống trùng lặp khi CHECK IN nhiều lần hoặc CHECK OUT nhiều lần.
- Không cho phép CHECK OUT nếu chưa có lượt CHECK IN hợp lệ trong ngày.
"""

import base64
import logging
import os
from datetime import date, datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.database import get_db
from backend.app.models.admin import Admin
from backend.app.models.worker import Worker
from backend.app.repositories.attendance_repository import attendance_repository
from backend.app.repositories.worker_repository import worker_repository
from backend.app.repositories.gate_pass_repository import gate_pass_repository
from backend.app.repositories.system_setting_repository import system_setting_repository
from backend.app.repositories.admin_repository import admin_repository
from backend.app.schemas.attendance import (
    AttendanceCaptureRequest,
    AttendanceCaptureResponse,
    AttendanceListResponse,
    AttendanceRecordResponse,
    AttendanceCheckResponse,
    AttendanceStatsResponse,
    AdminDashboardMetrics,
    HRDashboardMetrics,
    WorkerStatusItem,
)
from backend.app.services.auth_service import require_hr_or_admin, require_admin
from backend.app.services.ppe_detection_service import ppe_detection_service

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/attendance", tags=["Attendance"])


def _build_record_response(att) -> AttendanceRecordResponse:
    worker: Worker = att.worker
    checks = [
        AttendanceCheckResponse(
            id=c.id,
            action_type=c.action_type,
            helmet_detected=c.helmet_detected,
            vest_detected=c.vest_detected,
            ppe_confidence=c.ppe_confidence,
            result=c.result,
            image_path=c.image_path,
            created_at=c.created_at,
        )
        for c in (att.checks or [])
    ]
    return AttendanceRecordResponse(
        id=att.id,
        worker_id=att.worker_id,
        worker_code=worker.worker_code if worker else "—",
        worker_name=worker.full_name if worker else "—",
        department=worker.department if worker else None,
        work_area=getattr(worker, "work_area", None) if worker else None,
        work_date=att.work_date,
        check_in=att.check_in,
        check_out=att.check_out,
        status=att.status,
        checks=checks,
        created_at=att.created_at,
    )


# ──────────────────────────────────────────────────────────────
# POST /capture  —  Ghi nhận chấm công (kiosk, 2 đợt CHECK IN & CHECK OUT)
# ──────────────────────────────────────────────────────────────
@router.post(
    "/capture",
    response_model=AttendanceCaptureResponse,
    summary="Ghi nhận chấm công từ kiosk (CHECK IN / CHECK OUT)",
)
def capture_attendance(data: AttendanceCaptureRequest, db: Session = Depends(get_db)):
    """
    Tiếp nhận ảnh từ kiosk chấm công.
    Hệ thống chuẩn hoá quy trình 2 đợt:
    - Đợt 1 (CHECK IN): Yêu cầu người thật, PPE ĐẠT. Không cho phép check in trùng lặp.
    - Đợt 2 (CHECK OUT): Yêu cầu phải có lượt CHECK IN hợp lệ trong ngày. Không cho phép check out trùng lặp.
    """
    action = data.action_type.strip().upper()
    if action not in ("CHECK_IN", "CHECK_OUT"):
        raise HTTPException(status_code=400, detail="action_type phải là CHECK_IN hoặc CHECK_OUT.")

    # 1. Xác minh worker tồn tại
    worker_code = data.worker_code.strip().upper()
    worker = worker_repository.get_by_worker_code(db, worker_code)
    if not worker:
        raise HTTPException(
            status_code=404,
            detail=f"Mã công nhân '{worker_code}' không tồn tại trong hệ thống."
        )
    if worker.status != "ACTIVE":
        raise HTTPException(
            status_code=403,
            detail=f"Công nhân '{worker_code}' không còn hoạt động (trạng thái: {worker.status})."
        )

    now = datetime.now()
    today = now.date()

    # 2. Kiểm tra quy tắc chống trùng lặp và điều kiện hợp lệ
    existing_att = attendance_repository.get_by_worker_and_date(db, worker.id, today)

    if action == "CHECK_IN":
        if existing_att and existing_att.check_in is not None:
            ci_time = existing_att.check_in.strftime("%H:%M:%S")
            return AttendanceCaptureResponse(
                success=True,
                action_type=action,
                message=f"Công nhân {worker.full_name} ({worker_code}) đã CHECK IN vào ca hôm nay lúc {ci_time}. Không ghi nhận trùng lặp.",
                timestamp=now.strftime("%d/%m/%Y %H:%M:%S"),
                worker_code=worker_code,
                worker_name=worker.full_name,
                image_filename="",
                ppe_pass=True,
                ppe_status="Đã vào ca trước đó",
                overall_status="PASS",
                reasons=["Đã ghi nhận CHECK IN trong ngày"],
            )

    elif action == "CHECK_OUT":
        # Không được CHECK OUT nếu chưa CHECK IN hợp lệ
        if not existing_att or existing_att.check_in is None:
            raise HTTPException(
                status_code=400,
                detail=f"Từ chối ra ca: Công nhân {worker.full_name} ({worker_code}) chưa có lượt CHECK IN vào ca hợp lệ trong ngày hôm nay."
            )
        # Không được CHECK OUT nhiều lần nếu đã check out rồi
        if existing_att.check_out is not None:
            co_time = existing_att.check_out.strftime("%H:%M:%S")
            return AttendanceCaptureResponse(
                success=True,
                action_type=action,
                message=f"Công nhân {worker.full_name} ({worker_code}) đã CHECK OUT ra ca hôm nay lúc {co_time}. Không ghi nhận trùng lặp.",
                timestamp=now.strftime("%d/%m/%Y %H:%M:%S"),
                worker_code=worker_code,
                worker_name=worker.full_name,
                image_filename="",
                ppe_pass=True,
                ppe_status="Đã ra ca trước đó",
                overall_status="PASS",
                reasons=["Đã ghi nhận CHECK OUT trong ngày"],
            )

    # 3. Decode và lưu ảnh
    img_str = data.image_base64
    if "," in img_str:
        raw_base64 = img_str.split(",")[1]
    else:
        raw_base64 = img_str

    try:
        image_bytes = base64.b64decode(raw_base64)
    except Exception:
        raise HTTPException(status_code=400, detail="Dữ liệu ảnh base64 không hợp lệ.")

    os.makedirs(settings.ATTENDANCE_IMAGE_PATH, exist_ok=True)
    timestamp_str = now.strftime("%Y%m%d_%H%M%S_%f")[:19]
    filename = f"{worker_code}_{action.lower()}_{timestamp_str}.jpg"
    file_path = os.path.join(settings.ATTENDANCE_IMAGE_PATH, filename)
    with open(file_path, "wb") as f:
        f.write(image_bytes)

    # 4. Kiểm tra PPE với YOLOv11
    ppe_res = ppe_detection_service.detect_base64(raw_base64, return_annotated=False)
    overall_status = ppe_res.get("overall_status", "UNKNOWN")
    ppe_pass = bool(ppe_res.get("ppe_pass", False))
    status_msg = ppe_res.get("status_message", "Chưa xác định")

    reasons = []
    for w in ppe_res.get("workers", []):
        reasons.extend(w.get("reasons", []))

    helmet_detected = ppe_res.get("helmet")
    vest_detected = ppe_res.get("safety_vest")

    # 5. Quyết định nghiệp vụ
    if action == "CHECK_IN":
        if overall_status == "PASS" and ppe_pass:
            is_success = True
            check_result = "PASS"
            msg = f"Vào ca thành công! Đạt chuẩn an toàn PPE ({worker.full_name})"
        elif overall_status == "FAIL":
            is_success = False
            check_result = "FAIL"
            msg = f"Từ chối vào ca: Vi phạm bảo hộ ({status_msg}). Vui lòng trang bị đủ mũ và áo bảo hộ!"
        else:
            is_success = False
            check_result = "UNKNOWN"
            msg = f"Chưa thể xác nhận: {status_msg}. Vui lòng đứng ngay ngắn trước camera và chụp lại!"
    else:  # CHECK_OUT
        is_success = True
        check_result = "PASS" if ppe_pass else ("FAIL" if overall_status == "FAIL" else "UNKNOWN")
        msg = f"Ra ca thành công! Trạng thái bảo hộ: {status_msg} ({worker.full_name})"

    # 6. Ghi vào Database
    if is_success:
        # Xác định trạng thái đi trễ nếu là CHECK IN
        att_status = "PRESENT"
        if action == "CHECK_IN":
            work_start = system_setting_repository.get(db, "work_start_time", "08:00")
            grace_mins = int(system_setting_repository.get(db, "late_grace_period_mins", "15"))
            try:
                sh, sm = map(int, work_start.split(":"))
                limit_time = datetime.combine(today, datetime.min.time().replace(hour=sh, minute=sm)) + timedelta(minutes=grace_mins)
                if now > limit_time:
                    att_status = "LATE"
            except Exception:
                pass

        if existing_att is None:
            existing_att = attendance_repository.create(
                db=db,
                worker_id=worker.id,
                work_date=today,
                check_in=now if action == "CHECK_IN" else None,
                check_out=now if action == "CHECK_OUT" else None,
                status=att_status,
            )
        else:
            if action == "CHECK_IN":
                existing_att = attendance_repository.update_check_in(db, existing_att, now, status=att_status)
            else:
                existing_att = attendance_repository.update_check_out(db, existing_att, now)

        # Ghi attendance_check log
        attendance_repository.create_check(
            db=db,
            attendance_id=existing_att.id,
            action_type=action,
            result=check_result,
            helmet_detected=helmet_detected,
            vest_detected=vest_detected,
            ppe_confidence=ppe_res.get("confidence"),
            image_path=f"{settings.ATTENDANCE_IMAGE_PATH}/{filename}".replace("\\", "/"),
        )

        logger.info(
            f"[Attendance] {action} hợp lệ: worker={worker_code}, "
            f"ppe={check_result}, file={filename}"
        )
    else:
        # Ghi log check vi phạm nếu có bản ghi attendance hôm nay (hoặc tạo tạm để lưu vết vi phạm PPE)
        if existing_att:
            attendance_repository.create_check(
                db=db,
                attendance_id=existing_att.id,
                action_type=action,
                result=check_result,
                helmet_detected=helmet_detected,
                vest_detected=vest_detected,
                ppe_confidence=ppe_res.get("confidence"),
                image_path=f"{settings.ATTENDANCE_IMAGE_PATH}/{filename}".replace("\\", "/"),
            )

    return AttendanceCaptureResponse(
        success=is_success,
        action_type=action,
        message=msg,
        timestamp=now.strftime("%d/%m/%Y %H:%M:%S"),
        worker_code=worker_code,
        worker_name=worker.full_name,
        image_filename=filename,
        ppe_pass=ppe_pass,
        ppe_status=status_msg,
        overall_status=overall_status,
        helmet=helmet_detected,
        safety_vest=vest_detected,
        reasons=list(set(reasons)),
    )


# ──────────────────────────────────────────────────────────────
# GET /today  —  Danh sách chấm công hôm nay
# ──────────────────────────────────────────────────────────────
@router.get(
    "/today",
    response_model=AttendanceListResponse,
    summary="Danh sách chấm công hôm nay",
)
def get_today_attendance(
    department: Optional[str] = Query(None, description="Lọc theo phòng ban"),
    skip: int = Query(0, ge=0),
    limit: int = Query(200, ge=1, le=500),
    db: Session = Depends(get_db),
    current_user: Admin = Depends(require_hr_or_admin),
):
    """Lấy toàn bộ bản ghi chấm công trong ngày hôm nay."""
    filter_dept = department
    if getattr(current_user, "role", "ADMIN") == "HR":
        user_scope = getattr(current_user, "department_scope", "ALL")
        if user_scope and user_scope != "ALL" and not department:
            filter_dept = user_scope

    today = date.today()
    records, total = attendance_repository.get_by_date(
        db, today, department=filter_dept, skip=skip, limit=limit
    )
    return AttendanceListResponse(
        success=True,
        total=total,
        date_filter=today.strftime("%d/%m/%Y"),
        data=[_build_record_response(r) for r in records],
    )


# ──────────────────────────────────────────────────────────────
# GET /history  —  Lịch sử chấm công theo khoảng ngày
# ──────────────────────────────────────────────────────────────
@router.get(
    "/history",
    response_model=AttendanceListResponse,
    summary="Lịch sử chấm công theo khoảng ngày",
)
def get_attendance_history(
    from_date: Optional[str] = Query(None, description="Từ ngày (YYYY-MM-DD), mặc định 7 ngày trước"),
    to_date: Optional[str] = Query(None, description="Đến ngày (YYYY-MM-DD), mặc định hôm nay"),
    worker_code: Optional[str] = Query(None, description="Lọc theo mã công nhân"),
    department: Optional[str] = Query(None, description="Lọc theo bộ phận"),
    skip: int = Query(0, ge=0),
    limit: int = Query(200, ge=1, le=500),
    db: Session = Depends(get_db),
    current_user: Admin = Depends(require_hr_or_admin),
):
    """Lịch sử chấm công theo khoảng ngày, lọc theo công nhân hoặc bộ phận."""
    today = date.today()
    try:
        fd = date.fromisoformat(from_date) if from_date else today - timedelta(days=6)
        td = date.fromisoformat(to_date) if to_date else today
    except ValueError:
        raise HTTPException(status_code=400, detail="Định dạng ngày không hợp lệ. Dùng YYYY-MM-DD.")

    if fd > td:
        raise HTTPException(status_code=400, detail="from_date phải nhỏ hơn hoặc bằng to_date.")

    worker_id = None
    if worker_code:
        w = worker_repository.get_by_worker_code(db, worker_code.strip().upper())
        if not w:
            raise HTTPException(status_code=404, detail=f"Không tìm thấy công nhân '{worker_code}'.")
        worker_id = w.id

    filter_dept = department
    if getattr(current_user, "role", "ADMIN") == "HR":
        user_scope = getattr(current_user, "department_scope", "ALL")
        if user_scope and user_scope != "ALL" and not department:
            filter_dept = user_scope

    records, total = attendance_repository.get_range(
        db=db,
        from_date=fd, to_date=td,
        worker_id=worker_id,
        department=filter_dept,
        skip=skip, limit=limit,
    )
    return AttendanceListResponse(
        success=True,
        total=total,
        date_filter=f"{fd.strftime('%d/%m/%Y')} – {td.strftime('%d/%m/%Y')}",
        data=[_build_record_response(r) for r in records],
    )


# ──────────────────────────────────────────────────────────────
# GET /unmarked  —  Danh sách nhân viên chưa chấm công hôm nay (HR & Admin)
# ──────────────────────────────────────────────────────────────
@router.get(
    "/unmarked",
    summary="Danh sách công nhân chưa CHECK IN hôm nay",
)
def get_unmarked_workers(
    department: Optional[str] = Query(None, description="Lọc theo phòng ban"),
    db: Session = Depends(get_db),
    current_user: Admin = Depends(require_hr_or_admin),
):
    filter_dept = department
    if getattr(current_user, "role", "ADMIN") == "HR":
        user_scope = getattr(current_user, "department_scope", "ALL")
        if user_scope and user_scope != "ALL" and not department:
            filter_dept = user_scope

    today = date.today()
    unmarked = attendance_repository.get_unmarked_workers(db, today, department=filter_dept)
    return {
        "success": True,
        "date": today.strftime("%d/%m/%Y"),
        "total": len(unmarked),
        "data": [
            {
                "id": w.id,
                "worker_code": w.worker_code,
                "full_name": w.full_name,
                "department": w.department,
                "work_area": getattr(w, "work_area", None),
                "phone": w.phone,
                "status": "NOT_CHECKED_IN",
            }
            for w in unmarked
        ]
    }


# ──────────────────────────────────────────────────────────────
# GET /late  —  Danh sách nhân viên đi trễ hôm nay (HR & Admin)
# ──────────────────────────────────────────────────────────────
@router.get(
    "/late",
    summary="Danh sách công nhân đi trễ hôm nay",
)
def get_late_workers(
    department: Optional[str] = Query(None, description="Lọc theo phòng ban"),
    db: Session = Depends(get_db),
    current_user: Admin = Depends(require_hr_or_admin),
):
    filter_dept = department
    if getattr(current_user, "role", "ADMIN") == "HR":
        user_scope = getattr(current_user, "department_scope", "ALL")
        if user_scope and user_scope != "ALL" and not department:
            filter_dept = user_scope

    today = date.today()
    work_start = system_setting_repository.get(db, "work_start_time", "08:00")
    grace = int(system_setting_repository.get(db, "late_grace_period_mins", "15"))
    late_records = attendance_repository.get_late_workers(
        db, today, work_start_time=work_start, grace_minutes=grace, department=filter_dept
    )
    return {
        "success": True,
        "date": today.strftime("%d/%m/%Y"),
        "total": len(late_records),
        "data": [_build_record_response(r) for r in late_records]
    }


# ──────────────────────────────────────────────────────────────
# GET /admin-dashboard  —  Dashboard số liệu ADMIN
# ──────────────────────────────────────────────────────────────
@router.get(
    "/admin-dashboard",
    response_model=AdminDashboardMetrics,
    summary="Số liệu tổng quan cho Dashboard ADMIN",
)
def get_admin_dashboard_metrics(
    db: Session = Depends(get_db),
    _: Admin = Depends(require_admin),
):
    today = date.today()
    total_workers = worker_repository.count(db, status="ACTIVE")
    total_hr = admin_repository.count(db, role="HR")
    ci_count = attendance_repository.count_today_check_in(db, today)
    co_count = attendance_repository.count_today_check_out(db, today)
    not_ci_count = max(0, total_workers - ci_count)
    pending_gp = gate_pass_repository.count_by_status(db, "PENDING")
    outside_gp = gate_pass_repository.count_by_status(db, "OUTSIDE")
    overdue_gp = gate_pass_repository.count_by_status(db, "OVERDUE")
    ppe_fails  = attendance_repository.count_ppe_result_today(db, today, "FAIL")
    rate = round((ci_count / total_workers * 100), 1) if total_workers > 0 else 0.0

    return AdminDashboardMetrics(
        today=today.strftime("%d/%m/%Y"),
        total_workers=total_workers,
        total_hr_accounts=total_hr,
        checked_in_count=ci_count,
        not_checked_in_count=not_ci_count,
        checked_out_count=co_count,
        pending_gate_pass_count=pending_gp,
        outside_workers_count=outside_gp,
        overdue_gate_pass_count=overdue_gp,
        ppe_alerts_today=ppe_fails,
        attendance_rate=rate,
    )


# ──────────────────────────────────────────────────────────────
# GET /hr-dashboard  —  Dashboard số liệu HR
# ──────────────────────────────────────────────────────────────
@router.get(
    "/hr-dashboard",
    response_model=HRDashboardMetrics,
    summary="Số liệu tổng quan cho Dashboard HR",
)
def get_hr_dashboard_metrics(
    db: Session = Depends(get_db),
    current_user: Admin = Depends(require_hr_or_admin),
):
    today = date.today()
    user_scope = getattr(current_user, "department_scope", "ALL")
    filter_dept = user_scope if user_scope and user_scope != "ALL" else None

    total_workers = worker_repository.count(db, department=filter_dept, status="ACTIVE")
    ci_count = attendance_repository.count_today_check_in(db, today, department=filter_dept)
    co_count = attendance_repository.count_today_check_out(db, today, department=filter_dept)
    not_ci_count = max(0, total_workers - ci_count)

    work_start = system_setting_repository.get(db, "work_start_time", "08:00")
    work_end = system_setting_repository.get(db, "work_end_time", "17:00")
    lunch_start = system_setting_repository.get(db, "lunch_break_start", "12:00")
    lunch_end = system_setting_repository.get(db, "lunch_break_end", "13:00")
    grace = int(system_setting_repository.get(db, "late_grace_period_mins", "15"))

    late_records = attendance_repository.get_late_workers(
        db, today, work_start_time=work_start, grace_minutes=grace, department=filter_dept
    )
    late_count = len(late_records)

    pending_gp = gate_pass_repository.count_by_status(db, "PENDING", department=filter_dept)
    outside_gp = gate_pass_repository.count_by_status(db, "OUTSIDE", department=filter_dept)
    overdue_gp = gate_pass_repository.count_by_status(db, "OVERDUE", department=filter_dept)
    ppe_fails  = attendance_repository.count_ppe_result_today(db, today, "FAIL", department=filter_dept)

    return HRDashboardMetrics(
        today=today.strftime("%d/%m/%Y"),
        managed_workers_count=total_workers,
        checked_in_count=ci_count,
        not_checked_in_count=not_ci_count,
        checked_out_count=co_count,
        late_workers_count=late_count,
        pending_gate_pass_count=pending_gp,
        outside_workers_count=outside_gp,
        overdue_gate_pass_count=overdue_gp,
        ppe_alerts_today=ppe_fails,
        lunch_break_info=f"{lunch_start} - {lunch_end}",
        work_time_info=f"{work_start} - {work_end}",
    )


# ──────────────────────────────────────────────────────────────
# GET /stats  —  Thống kê cơ bản tương thích ngược
# ──────────────────────────────────────────────────────────────
@router.get(
    "/stats",
    response_model=AttendanceStatsResponse,
    summary="Thống kê chấm công tổng quan",
)
def get_attendance_stats(
    db: Session = Depends(get_db),
    _: Admin = Depends(require_hr_or_admin),
):
    today = date.today()
    total_check_in  = attendance_repository.count_today_check_in(db, today)
    total_check_out = attendance_repository.count_today_check_out(db, today)
    total_ppe_pass  = attendance_repository.count_ppe_result_today(db, today, "PASS")
    total_ppe_fail  = attendance_repository.count_ppe_result_today(db, today, "FAIL")
    total_workers   = worker_repository.count(db, status="ACTIVE")
    attendance_rate = round((total_check_in / total_workers * 100), 1) if total_workers else 0.0

    return AttendanceStatsResponse(
        today=today.strftime("%d/%m/%Y"),
        total_check_in=total_check_in,
        total_check_out=total_check_out,
        total_ppe_pass=total_ppe_pass,
        total_ppe_fail=total_ppe_fail,
        total_workers=total_workers,
        attendance_rate=attendance_rate,
    )
