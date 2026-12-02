"""
ORM models cho quy trình quét khuôn mặt 3D (v2.1).

Ba bảng mới, KHÔNG sửa/xóa bảng cũ:
    - face_scan_sessions : một phiên quét (vòng đời SCANNING -> ... -> REGISTERED/WAITING_FOR_MODEL)
    - face_3d_models     : các file mô hình 3D sinh ra từ một phiên quét (GLB/OBJ/PLY)
    - face_consents      : bằng chứng đồng ý thu thập dữ liệu sinh trắc học của công nhân

Lưu ý: `scan_type` phân biệt rõ mô hình ƯỚC LƯỢNG từ webcam RGB
(`RGB_ESTIMATED_MESH`) và mô hình có chiều sâu thật từ depth camera
(`DEPTH_SENSOR_MESH`). Không bao giờ ghi nhận loại thứ hai nếu không có phần cứng depth.
"""

from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import relationship

from backend.app.database import Base


class FaceScanSession(Base):
    """Một phiên quét khuôn mặt 3D của một công nhân."""

    __tablename__ = "face_scan_sessions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    scan_id = Column(String(40), unique=True, nullable=False, index=True)
    worker_id = Column(
        Integer, ForeignKey("workers.id", ondelete="CASCADE"), nullable=False, index=True
    )

    # SCANNING | SCAN_COMPLETED | PROCESSING | COMPLETED | FAILED | CANCELLED
    status = Column(String(30), nullable=False, default="SCANNING", index=True)
    # RGB_ESTIMATED_MESH | DEPTH_SENSOR_MESH
    scan_type = Column(String(30), nullable=False, default="RGB_ESTIMATED_MESH")

    poses_received = Column(JSON, nullable=True)
    pose_coverage = Column(JSON, nullable=True)
    frames_accepted = Column(Integer, nullable=False, default=0)
    frames_rejected = Column(Integer, nullable=False, default=0)
    landmark_count = Column(Integer, nullable=True)
    vertex_count = Column(Integer, nullable=True)
    triangle_count = Column(Integer, nullable=True)
    quality_score = Column(Float, nullable=True)

    # ArcFace
    arcface_status = Column(String(30), nullable=False, default="PENDING")
    arcface_model_version = Column(String(50), nullable=True)
    embeddings_created = Column(Integer, nullable=False, default=0)

    # Kết quả cuối cùng ghi lên workers.face_registration_status
    resulting_face_status = Column(String(30), nullable=True)

    created_by = Column(String(50), nullable=True)
    device_info = Column(JSON, nullable=True)
    notes = Column(Text, nullable=True)
    error_message = Column(Text, nullable=True)
    storage_dir = Column(String(255), nullable=True)

    started_at = Column(DateTime, default=datetime.now, nullable=False)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now, nullable=False)
    completed_at = Column(DateTime, nullable=True)

    models = relationship(
        "Face3DModel",
        back_populates="session",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    worker = relationship("Worker")


class Face3DModel(Base):
    """Một file mô hình 3D (GLB/OBJ/PLY) thuộc một phiên quét."""

    __tablename__ = "face_3d_models"

    id = Column(Integer, primary_key=True, autoincrement=True)
    session_id = Column(
        Integer,
        ForeignKey("face_scan_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    worker_id = Column(
        Integer, ForeignKey("workers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    scan_id = Column(String(40), nullable=False, index=True)

    model_format = Column(String(10), nullable=False)  # GLB | OBJ | PLY | JSON
    file_path = Column(String(255), nullable=False)
    file_size_bytes = Column(Integer, nullable=True)
    vertex_count = Column(Integer, nullable=True)
    triangle_count = Column(Integer, nullable=True)
    point_count = Column(Integer, nullable=True)
    is_primary = Column(Boolean, nullable=False, default=False)
    model_version = Column(String(50), nullable=True)
    created_at = Column(DateTime, default=datetime.now, nullable=False)

    session = relationship("FaceScanSession", back_populates="models")


class FaceConsent(Base):
    """Đồng ý thu thập & xử lý dữ liệu sinh trắc học khuôn mặt."""

    __tablename__ = "face_consents"

    id = Column(Integer, primary_key=True, autoincrement=True)
    worker_id = Column(
        Integer, ForeignKey("workers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    consent_version = Column(String(20), nullable=False, default="1.0")
    method = Column(String(30), nullable=False, default="HR_WITNESSED")
    granted_by = Column(String(50), nullable=True)
    granted_at = Column(DateTime, default=datetime.now, nullable=False)
    revoked_at = Column(DateTime, nullable=True)
    notes = Column(Text, nullable=True)
