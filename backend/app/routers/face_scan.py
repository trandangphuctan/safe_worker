"""
Face Scan 3D API Router — quét khuôn mặt 3D + ArcFace enrollment (v2.1).

Bổ sung endpoint mới, KHÔNG trùng lặp với:
    POST /api/workers/{id}/face-registration/prepare   (legacy, giữ nguyên)
    POST /api/workers/{id}/face-registration/cancel    (legacy, giữ nguyên)

Phân quyền:
    - Ghi (tạo phiên, gửi frame, hoàn tất, cấp/thu hồi consent): CHỈ HR.
    - Đọc metadata/trạng thái: HR và ADMIN (ADMIN chỉ giám sát).
    - Tải mô hình 3D / xóa dữ liệu quét: HR (trong department_scope) hoặc ADMIN.
    - Không endpoint nào trả embedding ra ngoài.
"""

from __future__ import annotations

import logging
import os
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.database import get_db
from backend.app.models.admin import Admin
from backend.app.repositories.audit_log_repository import audit_log_repository
from backend.app.schemas.face_scan import (
    FaceConsentRequest,
    FaceConsentResponse,
    FaceScanCapabilitiesResponse,
    FaceScanCompleteResponse,
    FaceScanDeleteResponse,
    FaceScanSessionInfo,
    FaceScanStartRequest,
    FaceScanStartResponse,
    PoseUploadRequest,
    PoseUploadResponse,
)
from backend.app.services.auth_service import (
    enforce_department_scope,
    get_current_user,
    require_admin,
    require_hr_or_admin,
)
from backend.app.services.face_scan_service import face_scan_service
from backend.app.services.worker_service import worker_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/workers", tags=["Face Scan 3D"])
meta_router = APIRouter(prefix="/face-scan", tags=["Face Scan 3D"])


def require_hr(current_user: Admin = Depends(get_current_user)) -> Admin:
    """Chỉ HR được phép thực hiện nghiệp vụ đăng ký khuôn mặt."""
    if getattr(current_user, "role", "") != "HR":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "Truy cập bị từ chối: chỉ tài khoản HR được phép đăng ký khuôn mặt. "
                "ADMIN chỉ được giám sát dữ liệu."
            ),
        )
    return current_user


def _ip(request: Request) -> Optional[str]:
    return request.client.host if request.client else None


def _log(db: Session, user: Admin, action: str, worker_id: int, details: str, request: Request) -> None:
    audit_log_repository.log(
        db=db,
        username=user.username,
        role=getattr(user, "role", "HR"),
        action=action,
        user_id=user.id,
        target_type="WORKER",
        target_id=str(worker_id),
        details=details,
        ip_address=_ip(request),
    )


# ══════════════════════════════════════════════════════════════════
# Capabilities (dùng cho UI hiển thị trung thực trạng thái model)
# ══════════════════════════════════════════════════════════════════

@meta_router.get(
    "/capabilities",
    response_model=FaceScanCapabilitiesResponse,
    summary="Năng lực quét 3D & ArcFace hiện có",
)
def get_face_scan_capabilities(_: Admin = Depends(require_hr_or_admin)):
    caps = face_scan_service.capabilities()
    return FaceScanCapabilitiesResponse(
        success=True,
        arcface=caps["arcface"],
        face_mesh=caps["face_mesh"],
        depth_supported=caps["depth_supported"],
        scan_type_default="RGB_ESTIMATED_MESH",
    )


@meta_router.get(
    "/sessions",
    summary="Nhật ký kỹ thuật các phiên quét (ADMIN)",
)
def list_face_scan_sessions(
    limit: int = 100,
    db: Session = Depends(get_db),
    _: Admin = Depends(require_admin),
):
    """
    Thông số kỹ thuật của các phiên quét (số đỉnh, số tam giác, embedding, model version…).
    CHỈ dành cho trang kỹ thuật của ADMIN — không hiển thị trong nghiệp vụ HR.
    Không trả về vector embedding.
    """
    return {
        "success": True,
        "data": face_scan_service.list_sessions(db, limit=limit),
        "arcface": face_scan_service.capabilities()["arcface"],
    }


# ══════════════════════════════════════════════════════════════════
# Consent
# ══════════════════════════════════════════════════════════════════

@router.post(
    "/{worker_id}/face-consent",
    response_model=FaceConsentResponse,
    summary="Ghi nhận đồng ý thu thập dữ liệu sinh trắc học",
)
def grant_face_consent(
    worker_id: int,
    data: FaceConsentRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Admin = Depends(require_hr),
):
    worker = worker_service.get_worker(db=db, worker_id=worker_id)
    enforce_department_scope(current_user, worker.department, "dữ liệu khuôn mặt")

    if not data.granted:
        revoked = face_scan_service.revoke_consent(db, worker)
        _log(db, current_user, "REVOKE_FACE_CONSENT", worker_id,
             f"Thu hồi đồng ý sinh trắc học '{worker.worker_code}'", request)
        return FaceConsentResponse(
            success=True,
            worker_id=worker_id,
            consent_granted=False,
            message="Đã thu hồi đồng ý thu thập dữ liệu sinh trắc học." if revoked else "Không có consent đang hiệu lực.",
        )

    consent = face_scan_service.grant_consent(
        db=db,
        worker=worker,
        granted_by=current_user.username,
        consent_version=data.consent_version,
        method=data.method,
        notes=data.notes,
    )
    _log(db, current_user, "GRANT_FACE_CONSENT", worker_id,
         f"Ghi nhận đồng ý sinh trắc học v{consent.consent_version} cho '{worker.worker_code}'", request)
    return FaceConsentResponse(
        success=True,
        worker_id=worker_id,
        consent_granted=True,
        consent_version=consent.consent_version,
        granted_by=consent.granted_by,
        granted_at=consent.granted_at,
        message="Đã ghi nhận đồng ý thu thập dữ liệu sinh trắc học.",
    )


@router.get(
    "/{worker_id}/face-consent",
    response_model=FaceConsentResponse,
    summary="Trạng thái đồng ý sinh trắc học",
)
def get_face_consent(
    worker_id: int,
    db: Session = Depends(get_db),
    current_user: Admin = Depends(require_hr_or_admin),
):
    worker = worker_service.get_worker(db=db, worker_id=worker_id)
    enforce_department_scope(current_user, worker.department, "dữ liệu khuôn mặt")
    consent = face_scan_service.get_active_consent(db, worker_id)
    return FaceConsentResponse(
        success=True,
        worker_id=worker_id,
        consent_granted=consent is not None,
        consent_version=consent.consent_version if consent else None,
        granted_by=consent.granted_by if consent else None,
        granted_at=consent.granted_at if consent else None,
        message="Có consent đang hiệu lực." if consent else "Chưa có consent.",
    )


# ══════════════════════════════════════════════════════════════════
# Phiên quét
# ══════════════════════════════════════════════════════════════════

@router.post(
    "/{worker_id}/face-scan/sessions",
    response_model=FaceScanStartResponse,
    summary="Khởi tạo phiên quét khuôn mặt 3D",
)
def start_face_scan(
    worker_id: int,
    data: FaceScanStartRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Admin = Depends(require_hr),
):
    worker = worker_service.get_worker(db=db, worker_id=worker_id)
    enforce_department_scope(current_user, worker.department, "đăng ký khuôn mặt")

    if not data.consent_ack and not face_scan_service.get_active_consent(db, worker_id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cần xác nhận đồng ý thu thập dữ liệu sinh trắc học trước khi quét.",
        )
    if data.consent_ack and not face_scan_service.get_active_consent(db, worker_id):
        face_scan_service.grant_consent(
            db=db,
            worker=worker,
            granted_by=current_user.username,
            notes="HR xác nhận tại thời điểm bắt đầu quét.",
        )

    session = face_scan_service.create_session(
        db=db,
        worker=worker,
        created_by=current_user.username,
        scan_type=data.scan_type,
        device_info=data.device_info,
        is_re_register=data.is_re_register,
    )
    _log(db, current_user, "START_FACE_SCAN_3D", worker_id,
         f"Bắt đầu quét 3D '{worker.worker_code}' (scan_id={session.scan_id}, type={session.scan_type})", request)

    arc = face_scan_service.capabilities()["arcface"]
    return FaceScanStartResponse(
        success=True,
        message=(
            "Đã tạo phiên quét. Hướng dẫn công nhân nhìn thẳng, xoay trái, xoay phải rồi trở về chính diện."
            if arc["available"]
            else "Đã tạo phiên quét. Lưu ý: chưa có trọng số ArcFace — phiên quét sẽ ở trạng thái WAITING_FOR_MODEL."
        ),
        session=face_scan_service.to_info(session, worker),
        arcface_available=bool(arc["available"]),
        scan_type=session.scan_type,
    )


@router.get(
    "/{worker_id}/face-scan/sessions/{scan_id}",
    response_model=FaceScanSessionInfo,
    summary="Trạng thái phiên quét",
)
def get_face_scan_session(
    worker_id: int,
    scan_id: str,
    db: Session = Depends(get_db),
    current_user: Admin = Depends(require_hr_or_admin),
):
    worker = worker_service.get_worker(db=db, worker_id=worker_id)
    enforce_department_scope(current_user, worker.department, "dữ liệu khuôn mặt")
    session = face_scan_service.get_session(db, worker_id, scan_id)
    return face_scan_service.to_info(session, worker)


@router.get(
    "/{worker_id}/face-scan/latest",
    summary="Thông tin mô hình 3D mới nhất của công nhân",
)
def get_latest_face_scan(
    worker_id: int,
    db: Session = Depends(get_db),
    current_user: Admin = Depends(require_hr_or_admin),
):
    worker = worker_service.get_worker(db=db, worker_id=worker_id)
    enforce_department_scope(current_user, worker.department, "dữ liệu khuôn mặt")
    session = face_scan_service.latest_session(db, worker_id)
    if not session:
        return {
            "success": True,
            "session": None,
            "message": "Công nhân chưa có phiên quét khuôn mặt 3D nào.",
        }
    return {
        "success": True,
        "session": face_scan_service.to_info(session, worker),
        "message": "OK",
    }


@router.put(
    "/{worker_id}/face-scan/sessions/{scan_id}/poses",
    response_model=PoseUploadResponse,
    summary="Gửi dữ liệu một góc quét (FRONT/LEFT/RIGHT/FINAL)",
)
def upload_face_scan_pose(
    worker_id: int,
    scan_id: str,
    data: PoseUploadRequest,
    db: Session = Depends(get_db),
    current_user: Admin = Depends(require_hr),
):
    worker = worker_service.get_worker(db=db, worker_id=worker_id)
    enforce_department_scope(current_user, worker.department, "đăng ký khuôn mặt")
    session = face_scan_service.get_session(db, worker_id, scan_id)

    result = face_scan_service.save_pose(db=db, session=session, payload=data)
    info = face_scan_service.to_info(result["session"], worker)

    if result["accepted"] == 0:
        message = (
            f"Không có frame nào của góc {data.pose.upper()} đạt chất lượng. "
            "Vui lòng giữ khuôn mặt trong khung, đủ sáng và quét lại."
        )
        return PoseUploadResponse(
            success=False,
            message=message,
            session=info,
            accepted_frames=0,
            rejected_frames=result["rejected"],
            frame_results=result["results"],
        )

    return PoseUploadResponse(
        success=True,
        message=f"Đã nhận {result['accepted']} frame cho góc {data.pose.upper()}.",
        session=info,
        accepted_frames=result["accepted"],
        rejected_frames=result["rejected"],
        frame_results=result["results"],
    )


@router.post(
    "/{worker_id}/face-scan/sessions/{scan_id}/complete",
    response_model=FaceScanCompleteResponse,
    summary="Hoàn tất: dựng mô hình 3D + tạo embedding ArcFace",
)
def complete_face_scan(
    worker_id: int,
    scan_id: str,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Admin = Depends(require_hr),
):
    worker = worker_service.get_worker(db=db, worker_id=worker_id)
    enforce_department_scope(current_user, worker.department, "đăng ký khuôn mặt")
    session = face_scan_service.get_session(db, worker_id, scan_id)

    result = face_scan_service.complete_session(db=db, session=session, worker=worker)
    db.refresh(worker)

    _log(
        db, current_user, "COMPLETE_FACE_SCAN_3D", worker_id,
        f"Hoàn tất quét 3D '{worker.worker_code}' (scan_id={scan_id}): "
        f"status={result['session'].status}, embeddings={result['session'].embeddings_created}, "
        f"face_status={worker.face_registration_status}",
        request,
    )

    return FaceScanCompleteResponse(
        success=True,
        message=result["message"],
        session=face_scan_service.to_info(result["session"], worker),
        arcface_integrated=result["arcface_integrated"],
        registered=result["registered"],
        warnings=result["warnings"],
    )


@router.get(
    "/{worker_id}/face-scan/sessions/{scan_id}/model",
    summary="Tải mô hình 3D (GLB/OBJ/PLY) — có phân quyền và ghi audit",
)
def download_face_scan_model(
    worker_id: int,
    scan_id: str,
    request: Request,
    format: str = "glb",
    db: Session = Depends(get_db),
    current_user: Admin = Depends(require_hr_or_admin),
):
    worker = worker_service.get_worker(db=db, worker_id=worker_id)
    enforce_department_scope(current_user, worker.department, "mô hình khuôn mặt")
    session = face_scan_service.get_session(db, worker_id, scan_id)

    fmt = (format or "glb").strip().upper()
    if fmt not in ("GLB", "OBJ", "PLY"):
        raise HTTPException(status_code=400, detail="Định dạng không hỗ trợ. Chọn GLB, OBJ hoặc PLY.")

    target = next((m for m in (session.models or []) if m.model_format == fmt), None)
    if not target or not os.path.isfile(target.file_path):
        raise HTTPException(status_code=404, detail=f"Không có file {fmt} cho phiên quét này.")

    # Chặn path traversal: file phải nằm trong thư mục face_scans.
    root = os.path.abspath(settings.FACE_SCAN_PATH)
    if not os.path.abspath(target.file_path).startswith(root):
        raise HTTPException(status_code=403, detail="Đường dẫn mô hình không hợp lệ.")

    _log(db, current_user, "DOWNLOAD_FACE_3D_MODEL", worker_id,
         f"Tải mô hình {fmt} của '{worker.worker_code}' (scan_id={scan_id})", request)

    return FileResponse(
        path=target.file_path,
        media_type="application/octet-stream",
        filename=f"{worker.worker_code}_{scan_id[:8]}_face_mesh.{fmt.lower()}",
    )


@router.delete(
    "/{worker_id}/face-scan/sessions/{scan_id}",
    response_model=FaceScanDeleteResponse,
    summary="Xóa dữ liệu một phiên quét (HR trong scope hoặc ADMIN)",
)
def delete_face_scan(
    worker_id: int,
    scan_id: str,
    request: Request,
    db: Session = Depends(get_db),
    current_user: Admin = Depends(require_hr_or_admin),
):
    worker = worker_service.get_worker(db=db, worker_id=worker_id)
    enforce_department_scope(current_user, worker.department, "dữ liệu khuôn mặt")
    session = face_scan_service.get_session(db, worker_id, scan_id)
    was_completed = session.status == "COMPLETED"

    deleted = face_scan_service.delete_session(db=db, session=session, worker=worker)
    _log(db, current_user, "DELETE_FACE_SCAN_3D", worker_id,
         f"Xóa phiên quét 3D (scan_id={scan_id}) của '{worker.worker_code}', {deleted} tệp bị xóa", request)

    return FaceScanDeleteResponse(
        success=True,
        message=(
            "Đã xóa dữ liệu phiên quét và embedding liên quan."
            if was_completed
            else "Đã hủy phiên quét và xóa dữ liệu đã thu thập."
        ),
        deleted_files=deleted,
    )
