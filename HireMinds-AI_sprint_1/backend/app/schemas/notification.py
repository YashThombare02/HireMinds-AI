"""Pydantic schemas for notifications (Lane Y)."""
from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


class NotificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    type: str
    title: str
    message: str
    link: Optional[str] = None
    application_id: Optional[int] = None
    is_read: bool
    created_at: datetime


class NotificationListResponse(BaseModel):
    items: List[NotificationResponse]
    total: int
    unread_count: int


class NotificationPreferencesResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    email_enabled: bool
    muted_email_types: List[str]
    # Lets the UI explain why email is off even when the user has it enabled.
    email_available: bool = False


class NotificationPreferencesUpdate(BaseModel):
    email_enabled: bool
    muted_email_types: List[str] = Field(default_factory=list, max_length=50)
