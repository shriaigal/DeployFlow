import uuid
from datetime import datetime
from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict

T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    type: str
    title: str
    message: str
    project_id: uuid.UUID | None
    is_read: bool
    created_at: datetime


class StageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    position: int
    name: str
    status: str
    message: str | None
    started_at: datetime | None
    finished_at: datetime | None


class DeploymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    project_id: uuid.UUID
    version: int
    status: str
    trigger: str
    mode: str
    commit_sha: str | None
    created_at: datetime
    finished_at: datetime | None
    stages: list[StageOut] = []
    public_url: str | None = None


class LogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    created_at: datetime
    stage: str | None
    source: str
    level: str
    message: str


class DeploymentCreate(BaseModel):
    project_id: uuid.UUID
