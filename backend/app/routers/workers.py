"""
Workers API Router - Quản lý hồ sơ công nhân.

Endpoints:
    POST   /api/workers              → Đăng ký công nhân mới
    GET    /api/workers              → Danh sách công nhân
    GET    /api/workers/{worker_id}  → Chi tiết công nhân
    PUT    /api/workers/{worker_id}  → Cập nhật thông tin
    DELETE /api/workers/{worker_id}  → Xóa công nhân
    GET    /api/workers/check-code/{code} → Kiểm tra mã trùng
"""

import logging

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.schemas.worker import (
    WorkerCreateRequest,
    WorkerCreateResponse,
    WorkerResponse,
    WorkerListResponse,
    WorkerUpdateRequest,
)
from backend.app.services.worker_service import worker_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/workers", tags=["Workers"])


@router.post("", response_model=WorkerCreateResponse, summary="Đăng ký công nhân mới")
def register_worker(
    data: WorkerCreateRequest,
    db: Session = Depends(get_db)
):
    """
    Đăng ký hồ sơ công nhân mới vào hệ thống.

    Yêu cầu:
    - Mã công nhân phải duy nhất
    - Họ tên không được để trống
    - Ảnh khuôn mặt gửi dạng Base64 (tuỳ chọn nhưng khuyến nghị)
    """
    worker = worker_service.register_worker(db=db, data=data)
    return WorkerCreateResponse(
        success=True,
        message="Đăng ký công nhân thành công",
        data=WorkerResponse.model_validate(worker)
    )


@router.get("", response_model=WorkerListResponse, summary="Danh sách công nhân")
def list_workers(
    skip: int = Query(0, ge=0, description="Bỏ qua bao nhiêu bản ghi"),
    limit: int = Query(100, ge=1, le=500, description="Số lượng bản ghi tối đa"),
    db: Session = Depends(get_db)
):
    """Lấy danh sách tất cả công nhân đã đăng ký trong hệ thống."""
    workers, total = worker_service.list_workers(db=db, skip=skip, limit=limit)
    return WorkerListResponse(
        success=True,
        total=total,
        data=[WorkerResponse.model_validate(w) for w in workers]
    )


@router.get("/check-code/{worker_code}", summary="Kiểm tra mã công nhân trùng")
def check_worker_code(
    worker_code: str,
    db: Session = Depends(get_db)
):
    """Kiểm tra mã công nhân đã tồn tại trong hệ thống chưa."""
    from backend.app.repositories.worker_repository import worker_repository
    existing = worker_repository.get_by_worker_code(db, worker_code.strip().upper())
    return {
        "worker_code": worker_code.strip().upper(),
        "exists": existing is not None
    }


@router.get("/{worker_id}", response_model=WorkerResponse, summary="Chi tiết công nhân")
def get_worker(
    worker_id: int,
    db: Session = Depends(get_db)
):
    """Lấy thông tin chi tiết một công nhân theo ID."""
    worker = worker_service.get_worker(db=db, worker_id=worker_id)
    return WorkerResponse.model_validate(worker)


@router.put("/{worker_id}", response_model=WorkerCreateResponse, summary="Cập nhật công nhân")
def update_worker(
    worker_id: int,
    data: WorkerUpdateRequest,
    db: Session = Depends(get_db)
):
    """Cập nhật thông tin hồ sơ công nhân."""
    worker = worker_service.update_worker(db=db, worker_id=worker_id, data=data)
    return WorkerCreateResponse(
        success=True,
        message="Cập nhật thông tin công nhân thành công",
        data=WorkerResponse.model_validate(worker)
    )


@router.delete("/{worker_id}", summary="Xóa công nhân")
def delete_worker(
    worker_id: int,
    db: Session = Depends(get_db)
):
    """Xóa hồ sơ công nhân khỏi hệ thống."""
    worker_service.delete_worker(db=db, worker_id=worker_id)
    return {
        "success": True,
        "message": "Đã xóa công nhân thành công"
    }
