from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, ConfigDict, Field


class WorkAreaBase(BaseModel):
    code: str = Field(..., min_length=1, max_length=50, description="Mã khu vực")
    name: str = Field(..., min_length=1, max_length=100, description="Tên khu vực")
    risk_level: str = Field("MEDIUM", description="LOW, MEDIUM, HIGH")
    description: Optional[str] = None
    status: str = Field("ACTIVE", description="ACTIVE hoặc INACTIVE")


class WorkAreaCreate(WorkAreaBase):
    pass


class WorkAreaUpdate(BaseModel):
    name: Optional[str] = None
    risk_level: Optional[str] = None
    description: Optional[str] = None
    status: Optional[str] = None


class WorkAreaResponse(WorkAreaBase):
    id: int
    created_at: datetime
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class WorkAreaListResponse(BaseModel):
    success: bool = True
    total: int
    data: List[WorkAreaResponse]

