from datetime import datetime
from sqlalchemy import Column, Integer, String, DateTime, Date, Text
from sqlalchemy.orm import relationship

from backend.app.database import Base


class Worker(Base):
    __tablename__ = "workers"

    id = Column(Integer, primary_key=True, autoincrement=True)
    worker_code = Column(String(50), unique=True, nullable=False, index=True)
    full_name = Column(String(100), nullable=False)
    date_of_birth = Column(Date, nullable=True)
    gender = Column(String(10), nullable=True)
    phone = Column(String(20), nullable=True)
    department = Column(String(100), nullable=True)
    work_area = Column(String(100), nullable=True)
    position = Column(String(100), nullable=True)
    hire_date = Column(Date, nullable=True)
    face_image = Column(String(255), nullable=True)
    # Phase 2: ArcFace sẽ lưu embedding vector (JSON string) vào đây
    face_embedding = Column(Text, nullable=True, comment="ArcFace embedding vector (JSON). NULL cho đến khi tích hợp Phase 2.")
    face_registration_status = Column(
        String(30),
        nullable=False,
        default="NOT_REGISTERED",
        comment="NOT_REGISTERED, REGISTERING, REGISTERED, REGISTRATION_FAILED",
    )
    face_registered_at = Column(DateTime, nullable=True)
    face_registration_notes = Column(Text, nullable=True)
    status = Column(String(20), nullable=False, default="ACTIVE")
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    # Relationships
    face_embeddings = relationship("FaceEmbedding", back_populates="worker", cascade="all, delete-orphan")
    attendances = relationship("Attendance", back_populates="worker", cascade="all, delete-orphan")
    gate_passes = relationship("GatePassRequest", back_populates="worker", cascade="all, delete-orphan")
