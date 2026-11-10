from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, ConfigDict, Field


class DepartmentBase(BaseModel):
    code: str = Field(..., min_length=1, max_length=50, description="Mã phòng ban")
    name: str = Field(..., min_length=1, max_length=100, description="Tên phòng ban")
    manager_name: Optional[str] = Field(None, max_length=100)
    description: Optional[str] = None
    status: str = Field("ACTIVE", description="ACTIVE hoặc INACTIVE")


class DepartmentCreate(DepartmentBase):
    pass


class DepartmentUpdate(BaseModel):
    name: Optional[str] = None
    manager_name: Optional[str] = None
    description: Optional[str] = None
    status: Optional[str] = None


class DepartmentResponse(DepartmentBase):
    id: int
    created_at: datetime
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class DepartmentListResponse(BaseModel):
    success: bool = True
    total: int
    data: List[DepartmentResponse]

