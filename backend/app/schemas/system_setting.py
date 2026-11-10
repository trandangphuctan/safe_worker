from datetime import datetime
from typing import Optional, List, Dict
from pydantic import BaseModel, ConfigDict, Field


class SettingItem(BaseModel):
    key: str
    value: str
    description: Optional[str] = None
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class SettingsListResponse(BaseModel):
    success: bool = True
    data: List[SettingItem]


class SettingsUpdateRequest(BaseModel):
    settings: Dict[str, str] = Field(..., description="Cặp key-value cài đặt cần cập nhật")

