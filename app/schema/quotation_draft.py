from datetime import datetime
from typing import Any, Dict, Optional

from pydantic import BaseModel, ConfigDict


class DraftSave(BaseModel):
    title: Optional[str] = None
    client_name: Optional[str] = None
    item_count: int = 0
    total: float = 0
    data: Dict[str, Any]
    created_by: Optional[str] = None


class DraftSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: Optional[str] = None
    client_name: Optional[str] = None
    item_count: int
    total: float
    created_by: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class DraftFull(DraftSummary):
    data: Dict[str, Any]
