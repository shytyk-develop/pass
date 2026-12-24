import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models import RequestStatus


class RequestCreate(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    ts: datetime
    source: str
    level: str
    text: str


class RequestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    text: str
    status: RequestStatus
    branch: str | None
    preview_url: str | None
    pr_number: int | None
    created_at: datetime
    events: list[EventOut]


class FileChangeOut(BaseModel):
    filename: str
    additions: int
    deletions: int
    patch: str | None = None  # GitHub omits it for binary and very large files


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    login: str
    name: str | None
    avatar_url: str | None
