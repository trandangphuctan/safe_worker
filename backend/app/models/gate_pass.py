from datetime import datetime
from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey
from sqlalchemy.orm import relationship

from backend.app.database import Base


class GatePassRequest(Base):
    __tablename__ = "gate_pass_requests"

    id = Column(Integer, primary_key=True, autoincrement=True)
    worker_id = Column(Integer, ForeignKey("workers.id", ondelete="CASCADE"), nullable=False, index=True)
    expected_out_time = Column(DateTime, nullable=False)
    expected_in_time = Column(DateTime, nullable=False)
    reason = Column(Text, nullable=False)
    status = Column(String(20), nullable=False, default="PENDING")  # PENDING, APPROVED, REJECTED, OUTSIDE, RETURNED, OVERDUE, CANCELLED
    approver_id = Column(Integer, ForeignKey("admins.id", ondelete="SET NULL"), nullable=True)
    actual_out_time = Column(DateTime, nullable=True)
    actual_in_time = Column(DateTime, nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    # Relationships
    worker = relationship("Worker", back_populates="gate_passes")
    approver = relationship("Admin")

