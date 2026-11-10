from datetime import datetime
from sqlalchemy import Column, Integer, String, Text, DateTime

from backend.app.database import Base


class WorkArea(Base):
    __tablename__ = "work_areas"

    id = Column(Integer, primary_key=True, autoincrement=True)
    code = Column(String(50), unique=True, nullable=False, index=True)
    name = Column(String(100), nullable=False)
    risk_level = Column(String(20), nullable=False, default="MEDIUM")  # LOW, MEDIUM, HIGH
    description = Column(Text, nullable=True)
    status = Column(String(20), nullable=False, default="ACTIVE")
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

