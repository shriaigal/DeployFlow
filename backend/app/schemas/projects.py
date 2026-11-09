import re
import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

NAME_RE = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")


def _name(v: str) -> str:
    if not NAME_RE.match(v):
        raise ValueError("Name must be lowercase letters, digits and hyphens (DNS-label style)")
    return v


FRAMEWORKS = ("fastapi", "flask", "django", "node", "react-vite", "maven", "gradle")
Env = Literal["dev", "prod"]


class RepositoryIn(BaseModel):
    owner: str = Field(min_length=1, max_length=120, pattern=r"^[\w.-]+$")
    name: str = Field(min_length=1, max_length=120, pattern=r"^[\w.-]+$")
    branch: str = Field(default="main", max_length=120, pattern=r"^[\w./-]+$")


class ProjectCreate(BaseModel):
    name: str
    description: str | None = Field(default=None, max_length=500)
    source_type: Literal["github"] = "github"
    repository: RepositoryIn
    environment: Env = "dev"
    framework: Literal["fastapi", "flask", "django", "node", "react-vite", "maven", "gradle"] | None = None

    _v = field_validator("name")(_name)


class ProjectUpdate(BaseModel):
    name: str | None = None
    description: str | None = Field(default=None, max_length=500)
    environment: Env | None = None
    framework: Literal["fastapi", "flask", "django", "node", "react-vite", "maven", "gradle"] | None = None

    @field_validator("name")
    @classmethod
    def _n(cls, v):
        return _name(v) if v is not None else v


class RepositoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    owner: str
    name: str
    url: str
    branch: str
    connection_status: str
    last_commit_sha: str | None = None


class ProjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    description: str | None
    source_type: str
    status: str
    detected_language: str | None
    detected_framework: str | None
    detected_config: dict | None
    environment: str = "dev"
    created_at: datetime
    repository: RepositoryOut | None = None
    app_status: str = "not_deployed"
    latest_deployment_id: uuid.UUID | None = None
    latest_deployment_version: int | None = None
