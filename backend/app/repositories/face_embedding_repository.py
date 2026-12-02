"""
Face Embedding Repository — CRUD cho bảng face_embeddings.

Lưu, đọc và quản lý các embedding ArcFace theo worker_id.
"""

from __future__ import annotations

import json
import logging
from typing import Any, List, Optional

from sqlalchemy.orm import Session

from backend.app.models.face_embedding import FaceEmbedding

logger = logging.getLogger(__name__)


class FaceEmbeddingRepository:

    @staticmethod
    def create(
        db: Session,
        worker_id: int,
        embedding: List[float],
        model_name: str,
        model_version: Optional[str] = None,
        pose_type: Optional[str] = None,
        quality_score: Optional[float] = None,
        scan_id: Optional[str] = None,
        frame_index: Optional[int] = None,
        aligned_path: Optional[str] = None,
        is_active: bool = True,
    ) -> FaceEmbedding:
        """Tạo bản ghi embedding mới."""
        record = FaceEmbedding(
            worker_id=worker_id,
            embedding=embedding,          # JSON column — SQLAlchemy tự serialize
            model_name=model_name,
            model_version=model_version,
            pose_type=pose_type,
            quality_score=quality_score,
            scan_id=scan_id,
            frame_index=frame_index,
            aligned_path=aligned_path,
            is_active=is_active,
        )
        db.add(record)
        db.commit()
        db.refresh(record)
        logger.info(
            "[FaceEmbeddingRepo] Lưu embedding worker_id=%s pose=%s quality=%.3f",
            worker_id, pose_type, quality_score or 0.0,
        )
        return record

    @staticmethod
    def get_active_by_worker(
        db: Session, worker_id: int
    ) -> List[FaceEmbedding]:
        """Lấy tất cả embedding đang active của một worker."""
        return (
            db.query(FaceEmbedding)
            .filter(
                FaceEmbedding.worker_id == worker_id,
                FaceEmbedding.is_active == True,
            )
            .order_by(FaceEmbedding.created_at.asc())
            .all()
        )

    @staticmethod
    def get_by_worker(
        db: Session, worker_id: int
    ) -> List[FaceEmbedding]:
        """Lấy tất cả embedding (kể cả inactive) của worker."""
        return (
            db.query(FaceEmbedding)
            .filter(FaceEmbedding.worker_id == worker_id)
            .order_by(FaceEmbedding.created_at.asc())
            .all()
        )

    @staticmethod
    def deactivate_all_by_worker(db: Session, worker_id: int) -> int:
        """
        Đánh dấu tất cả embedding cũ của worker là inactive
        (dùng trước khi lưu embedding mới khi đăng ký lại).
        Trả về số bản ghi đã deactivate.
        """
        rows = (
            db.query(FaceEmbedding)
            .filter(
                FaceEmbedding.worker_id == worker_id,
                FaceEmbedding.is_active == True,
            )
            .all()
        )
        for r in rows:
            r.is_active = False
        db.commit()
        logger.info(
            "[FaceEmbeddingRepo] Deactivate %d embedding(s) của worker_id=%s",
            len(rows), worker_id,
        )
        return len(rows)

    @staticmethod
    def get_all_active_gallery(db: Session) -> List[dict]:
        """
        Lấy toàn bộ gallery (worker_id, worker_code, embedding vector)
        dùng cho nhận diện 1:N tại kiosk.
        Embedding được trả về dạng list[float] sẵn sàng tính cosine.
        """
        from backend.app.models.worker import Worker  # tránh circular import

        rows = (
            db.query(FaceEmbedding, Worker.worker_code, Worker.full_name)
            .join(Worker, FaceEmbedding.worker_id == Worker.id)
            .filter(
                FaceEmbedding.is_active == True,
                Worker.status == "ACTIVE",
            )
            .all()
        )

        gallery = []
        for fe, worker_code, full_name in rows:
            emb = fe.embedding
            # JSON column có thể trả về str hoặc list tuỳ driver
            if isinstance(emb, str):
                try:
                    emb = json.loads(emb)
                except Exception:
                    continue
            if not isinstance(emb, list):
                continue
            gallery.append({
                "worker_id": fe.worker_id,
                "worker_code": worker_code,
                "full_name": full_name,
                "embedding": emb,
                "pose_type": fe.pose_type,
                "quality_score": fe.quality_score,
            })
        return gallery

    @staticmethod
    def count_active_by_worker(db: Session, worker_id: int) -> int:
        return (
            db.query(FaceEmbedding)
            .filter(
                FaceEmbedding.worker_id == worker_id,
                FaceEmbedding.is_active == True,
            )
            .count()
        )


face_embedding_repository = FaceEmbeddingRepository()
