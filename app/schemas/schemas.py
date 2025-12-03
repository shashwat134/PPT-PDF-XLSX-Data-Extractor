from pydantic import BaseModel, Field
from typing import Optional, Any
from datetime import datetime


class ApiResponse(BaseModel):
    """Standard API response"""
    status_code: int
    message: str
    data: Optional[Any] = None
    timestamp: str = Field(default_factory=lambda: datetime.utcnow().isoformat())