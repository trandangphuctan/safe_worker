from datetime import datetime
from sqlalchemy import Column, Integer, String, DateTime

from backend.app.database import Base


class Admin(Base):
    __tablename__ = "admins"

    id = Column(Integer, primary_key=True, autoincrement=True)
    username = Column(String(50), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    full_name = Column(String(100), nullable=False)
    role = Column(String(20), nullable=False, default="ADMIN")  # 'ADMIN' hoặc 'HR'
    status = Column(String(20), nullable=False, default="ACTIVE")  # 'ACTIVE' hoặc 'LOCKED'
    department_scope = Column(String(255), nullable=True, default="ALL")  # 'ALL' hoặc mã bộ phận
    email = Column(String(100), nullable=True)
    phone = Column(String(20), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
