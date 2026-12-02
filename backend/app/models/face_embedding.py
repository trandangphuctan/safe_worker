from datetime import datetime
from sqlalchemy import Column, Integer, String, Float, Boolean, DateTime, ForeignKey, JSON
from sqlalchemy.orm import relationship

from backend.app.database import Base


class FaceEmbedding(Base):
    __tablename__ = "face_embeddings"

    id = Column(Integer, primary_key=True, autoincrement=True)
    worker_id = Column(Integer, ForeignKey("workers.id", ondelete="CASCADE"), nullable=False, index=True)
    embedding = Column(JSON, nullable=False)
    model_name = Column(String(50), nullable=False)
    model_version = Column(String(50), nullable=True)
    pose_type = Column(String(20), nullable=True)  # FRONT, LEFT, RIGHT, FINAL
    quality_score = Column(Float, nullable=True)
    # v2.2: truy vết embedding về phiên quét 3D / frame / crop đã align
    scan_id = Column(String(40), nullable=True, index=True)
    frame_index = Column(Integer, nullable=True)
    aligned_path = Column(String(255), nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.now, nullable=False)

    # Relationships
    worker = relationship("Worker", back_populates="face_embeddings")
