from datetime import datetime
from sqlalchemy import Column, Integer, String, Float, Boolean, DateTime, Text, ForeignKey
from sqlalchemy.orm import relationship

from backend.app.database import Base


class AttendanceCheck(Base):
    __tablename__ = "attendance_checks"

    id = Column(Integer, primary_key=True, autoincrement=True)
    attendance_id = Column(Integer, ForeignKey("attendance.id", ondelete="CASCADE"), nullable=False, index=True)
    action_type = Column(String(20), nullable=False)
    face_similarity = Column(Float, nullable=True)
    liveness_score = Column(Float, nullable=True)
    helmet_detected = Column(Boolean, nullable=True)
    vest_detected = Column(Boolean, nullable=True)
    helmet_status = Column(String(20), nullable=True)
    vest_status = Column(String(20), nullable=True)
    ppe_confidence = Column(Float, nullable=True)
    result = Column(String(20), nullable=False)
    face_status = Column(String(30), nullable=True)
    failure_reason = Column(Text, nullable=True)
    work_area = Column(String(100), nullable=True)
    image_path = Column(String(255), nullable=True)
    created_at = Column(DateTime, default=datetime.now, nullable=False)

    # Relationships
    attendance = relationship("Attendance", back_populates="checks")
