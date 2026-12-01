"""
Gate Pass Router - Quản lý yêu cầu ra ngoài của công nhân trong giờ làm việc.
Hoạt động độc lập với 2 đợt chấm công CHECK IN và CHECK OUT.
"""

from datetime import datetime, date, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.models.admin import Admin
from backend.app.models.gate_pass import GatePassRequest
from backend.app.repositories.gate_pass_repository import gate_pass_repository
from backend.app.repositories.worker_repository import worker_repository
from backend.app.repositories.audit_log_repository import audit_log_repository
from backend.app.schemas.gate_pass import (
    GatePassCreateRequest,
    GatePassApproveRequest,
    GatePassActionRequest,
    GatePassResponse,
    GatePassListResponse,
)
from backend.app.services.auth_service import (
    require_hr_or_admin,
    resolve_department_scope,
    enforce_department_scope,
)

router = APIRouter(prefix="/gate-pass", tags=["Gate Pass (Yêu cầu ra ngoài)"])


def _build_gate_pass_response(req: GatePassRequest) -> GatePassResponse:
    w = req.worker
    approver = req.approver
    return GatePassResponse(
        id=req.id,
        worker_id=req.worker_id,
        worker_code=w.worker_code if w else "—",
        worker_name=w.full_name if w else "—",
        department=w.department if w else None,
        work_area=getattr(w, "work_area", None) if w else None,
        expected_out_time=req.expected_out_time,
        expected_in_time=req.expected_in_time,
        reason=req.reason,
        status=req.status,
        approver_id=req.approver_id,
        approver_name=approver.full_name if approver else None,
        actual_out_time=req.actual_out_time,
        actual_in_time=req.actual_in_time,
        notes=req.notes,
        created_at=req.created_at,
        updated_at=req.updated_at,
    )


@router.post("", response_model=GatePassResponse, summary="Tạo yêu cầu ra ngoài")
def create_gate_pass(
    data: GatePassCreateRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Admin = Depends(require_hr_or_admin),
):
    """
    Tạo đơn xin ra ngoài trong giờ làm việc cho công nhân.
    Admin hoặc HR có thể tạo giúp hoặc nhân viên tạo tại trạm.
    """
    worker = None
    if data.worker_id:
        worker = worker_repository.get_by_id(db, data.worker_id)
    elif data.worker_code:
        worker = worker_repository.get_by_worker_code(db, data.worker_code.strip().upper())

    if not worker:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Không tìm thấy công nhân."
        )

    enforce_department_scope(current_user, worker.department, "yêu cầu ra ngoài của công nhân")

    exp_out = data.expected_out_time or datetime.now()
    exp_in = data.expected_in_time or (exp_out + timedelta(hours=2))

    if exp_out >= exp_in:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Thời gian dự kiến ra ngoài phải nhỏ hơn thời gian dự kiến quay lại."
        )

    req = gate_pass_repository.create(
        db=db,
        worker_id=worker.id,
        expected_out_time=exp_out,
        expected_in_time=exp_in,
        reason=data.reason.strip(),
        notes=data.notes.strip() if data.notes else None,
    )

    ip = request.client.host if request.client else None
    audit_log_repository.log(
        db=db,
        username=current_user.username,
        role=getattr(current_user, "role", "ADMIN"),
        action="CREATE_GATE_PASS",
        user_id=current_user.id,
        target_type="GATE_PASS",
        target_id=str(req.id),
        details=f"Tạo yêu cầu ra ngoài cho công nhân '{worker.worker_code} - {worker.full_name}', lý do: {req.reason}",
        ip_address=ip,
    )

    return _build_gate_pass_response(req)


@router.get("", response_model=GatePassListResponse, summary="Danh sách yêu cầu ra ngoài")
def list_gate_passes(
    status_filter: Optional[str] = Query(None, description="Lọc theo trạng thái"),
    department: Optional[str] = Query(None, description="Lọc theo phòng ban"),
    worker_id: Optional[int] = Query(None, description="Lọc theo worker ID"),
    date_str: Optional[str] = Query(None, description="Lọc theo ngày (YYYY-MM-DD)"),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
    current_user: Admin = Depends(require_hr_or_admin),
):
    """Lấy danh sách yêu cầu ra ngoài. HR chỉ xem phạm vi quản lý nếu có cấu hình."""
    filter_dept = resolve_department_scope(current_user, department)

    work_date = None
    if date_str:
        try:
            work_date = date.fromisoformat(date_str)
        except ValueError:
            raise HTTPException(status_code=400, detail="Định dạng ngày không hợp lệ (YYYY-MM-DD).")

    records, total = gate_pass_repository.get_list(
        db=db,
        status=status_filter,
        department=filter_dept,
        worker_id=worker_id,
        work_date=work_date,
        skip=skip,
        limit=limit,
    )
    return GatePassListResponse(
        success=True,
        total=total,
        data=[_build_gate_pass_response(r) for r in records]
    )


@router.put("/{request_id}/approve", response_model=GatePassResponse, summary="Duyệt hoặc từ chối yêu cầu ra ngoài")
def approve_or_reject_gate_pass(
    request_id: int,
    data: GatePassApproveRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Admin = Depends(require_hr_or_admin),
):
    """HR hoặc Admin duyệt (APPROVED) hoặc từ chối (REJECTED) yêu cầu ra ngoài."""
    req = gate_pass_repository.get_by_id(db, request_id)
    if not req:
        raise HTTPException(status_code=404, detail="Không tìm thấy yêu cầu ra ngoài.")
    enforce_department_scope(current_user, req.worker.department if req.worker else None, "đơn ra ngoài")
    if req.status != "PENDING":
        raise HTTPException(status_code=400, detail=f"Chỉ có thể duyệt đơn đang chờ (PENDING). Hiện tại: {req.status}")

    status_choice = data.status.strip().upper()
    if status_choice not in ("APPROVED", "REJECTED"):
        raise HTTPException(status_code=400, detail="Trạng thái phải là APPROVED hoặc REJECTED.")

    updated_req = gate_pass_repository.approve_or_reject(
        db=db,
        req=req,
        approver_id=current_user.id,
        status=status_choice,
        notes=data.notes,
    )

    ip = request.client.host if request.client else None
    audit_log_repository.log(
        db=db,
        username=current_user.username,
        role=getattr(current_user, "role", "ADMIN"),
        action=f"{status_choice}_GATE_PASS",
        user_id=current_user.id,
        target_type="GATE_PASS",
        target_id=str(req.id),
        details=f"{'Đã duyệt' if status_choice == 'APPROVED' else 'Từ chối'} đơn ra ngoài của {req.worker.full_name if req.worker else 'công nhân'}",
        ip_address=ip,
    )

    return _build_gate_pass_response(updated_req)


@router.put("/{request_id}/mark-outside", response_model=GatePassResponse, summary="Ghi nhận công nhân đã ra ngoài")
def mark_gate_pass_outside(
    request_id: int,
    data: GatePassActionRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Admin = Depends(require_hr_or_admin),
):
    """Ghi nhận thực tế công nhân đã bước ra khỏi khu vực làm việc."""
    req = gate_pass_repository.get_by_id(db, request_id)
    if not req:
        raise HTTPException(status_code=404, detail="Không tìm thấy yêu cầu ra ngoài.")
    enforce_department_scope(current_user, req.worker.department if req.worker else None, "đơn ra ngoài")

    if req.status != "APPROVED":
        raise HTTPException(
            status_code=400,
            detail=f"Chỉ có thể ghi nhận ra ngoài khi đơn ở trạng thái ĐÃ DUYỆT (APPROVED). Hiện tại: {req.status}"
        )

    now = datetime.now()
    updated_req = gate_pass_repository.mark_outside(db=db, req=req, actual_out_time=now, notes=data.notes)

    ip = request.client.host if request.client else None
    audit_log_repository.log(
        db=db,
        username=current_user.username,
        role=getattr(current_user, "role", "ADMIN"),
        action="MARK_OUTSIDE_GATE_PASS",
        user_id=current_user.id,
        target_type="GATE_PASS",
        target_id=str(req.id),
        details=f"Ghi nhận công nhân '{req.worker.full_name if req.worker else ''}' đã ra ngoài lúc {now.strftime('%H:%M:%S')}",
        ip_address=ip,
    )

    return _build_gate_pass_response(updated_req)


@router.put("/{request_id}/mark-returned", response_model=GatePassResponse, summary="Ghi nhận công nhân đã quay lại")
def mark_gate_pass_returned(
    request_id: int,
    data: GatePassActionRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Admin = Depends(require_hr_or_admin),
):
    """Ghi nhận thực tế công nhân đã quay trở lại khu vực làm việc."""
    req = gate_pass_repository.get_by_id(db, request_id)
    if not req:
        raise HTTPException(status_code=404, detail="Không tìm thấy yêu cầu ra ngoài.")
    enforce_department_scope(current_user, req.worker.department if req.worker else None, "đơn ra ngoài")

    if req.status not in ("APPROVED", "OUTSIDE", "OVERDUE"):
        raise HTTPException(
            status_code=400,
            detail=f"Đơn ra ngoài hiện tại ({req.status}) không ở trạng thái cần ghi nhận quay lại."
        )

    now = datetime.now()
    updated_req = gate_pass_repository.mark_returned(db=db, req=req, actual_in_time=now, notes=data.notes)

    ip = request.client.host if request.client else None
    audit_log_repository.log(
        db=db,
        username=current_user.username,
        role=getattr(current_user, "role", "ADMIN"),
        action="MARK_RETURNED_GATE_PASS",
        user_id=current_user.id,
        target_type="GATE_PASS",
        target_id=str(req.id),
        details=f"Ghi nhận công nhân '{req.worker.full_name if req.worker else ''}' đã quay lại lúc {now.strftime('%H:%M:%S')}",
        ip_address=ip,
    )

    return _build_gate_pass_response(updated_req)


@router.put("/{request_id}/cancel", response_model=GatePassResponse, summary="Hủy yêu cầu ra ngoài")
def cancel_gate_pass(
    request_id: int,
    data: GatePassActionRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Admin = Depends(require_hr_or_admin),
):
    """Hủy đơn xin ra ngoài khi đang ở trạng thái PENDING hoặc APPROVED."""
    req = gate_pass_repository.get_by_id(db, request_id)
    if not req:
        raise HTTPException(status_code=404, detail="Không tìm thấy yêu cầu ra ngoài.")
    enforce_department_scope(current_user, req.worker.department if req.worker else None, "đơn ra ngoài")

    if req.status not in ("PENDING", "APPROVED"):
        raise HTTPException(
            status_code=400,
            detail=f"Chỉ có thể hủy đơn ở trạng thái PENDING hoặc APPROVED. Hiện tại: {req.status}",
        )

    updated_req = gate_pass_repository.cancel(db=db, req=req, notes=data.notes)
    ip = request.client.host if request.client else None
    audit_log_repository.log(
        db=db,
        username=current_user.username,
        role=getattr(current_user, "role", "ADMIN"),
        action="CANCEL_GATE_PASS",
        user_id=current_user.id,
        target_type="GATE_PASS",
        target_id=str(req.id),
        details=f"Đã hủy đơn ra ngoài #{req.id} của '{req.worker.full_name if req.worker else ''}'",
        ip_address=ip,
    )
    return _build_gate_pass_response(updated_req)

