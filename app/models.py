from __future__ import annotations

from datetime import datetime
from pydantic import BaseModel, Field


class CreateMailboxRequest(BaseModel):
    local_part: str | None = Field(default=None, min_length=1, max_length=64)


class MailboxResponse(BaseModel):
    id: str
    address: str
    token: str
    created_at: datetime


class MessageSummaryResponse(BaseModel):
    id: str
    sender: str
    recipients: list[str]
    subject: str
    created_at: datetime


class MessageDetailResponse(MessageSummaryResponse):
    text_body: str | None
    html_body: str | None
    raw_source: str
