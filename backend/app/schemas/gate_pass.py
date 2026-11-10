from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, ConfigDict, Field


class GatePassCreateRequest(BaseModel):
    worker_id: Optional[int] = None
    worker_code: Optional[str] = None
    expected_out_time: Optional[datetime] = None
    expected_in_time: Optional[datetime] = None
    reason: str = Field(..., min_length=2, description="Lý do ra ngoài")
    notes: Optional[str] = None


class GatePassApproveRequest(BaseModel):
    status: str = Field(..., description="APPROVED hoặc REJECTED")
    notes: Optional[str] = None


class GatePassActionRequest(BaseModel):
    notes: Optional[str] = None


class GatePassResponse(BaseModel):
    id: int
    worker_id: int
    worker_code: str
    worker_name: str
    department: Optional[str] = None
    work_area: Optional[str] = None
    expected_out_time: datetime
    expected_in_time: datetime
    reason: str
    status: str  # PENDING, APPROVED, REJECTED, OUTSIDE, RETURNED, OVERDUE, CANCELLED
    approver_id: Optional[int] = None
    approver_name: Optional[str] = None
    actual_out_time: Optional[datetime] = None
    actual_in_time: Optional[datetime] = None
    notes: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class GatePassListResponse(BaseModel):
    success: bool = True
    total: int
    data: List[GatePassResponse]

