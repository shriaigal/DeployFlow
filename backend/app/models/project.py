import uuid
from datetime import datetime

from sqlalchemy import Boolean, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, JsonType, pk, ts


class GithubConnection(Base):
    __tablename__ = "github_connections"
    id: Mapped[uuid.UUID] = pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    installation_id: Mapped[int] = mapped_column()
    account_login: Mapped[str] = mapped_column(String(120))
    encrypted_credentials: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="active")
    created_at: Mapped[datetime] = ts()
    __table_args__ = (UniqueConstraint("user_id", "installation_id"),)


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[uuid.UUID] = pk()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(63))
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    source_type: Mapped[str] = mapped_column(String(16))  # github | zip
    status: Mapped[str] = mapped_column(String(32), default="created", index=True)
    environment: Mapped[str] = mapped_column(String(16), default="dev", server_default="dev")
    detected_language: Mapped[str | None] = mapped_column(String(32), nullable=True)
    detected_framework: Mapped[str | None] = mapped_column(String(32), nullable=True)
    detected_config: Mapped[dict | None] = mapped_column(JsonType, nullable=True)
    build_plan: Mapped[dict | None] = mapped_column(JsonType, nullable=True)
    skip_tests: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    workspace_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = ts()
    __table_args__ = (UniqueConstraint("user_id", "name"),)


class Repository(Base):
    __tablename__ = "repositories"
    id: Mapped[uuid.UUID] = pk()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), unique=True)
    github_connection_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("github_connections.id", ondelete="SET NULL"), nullable=True)
    owner: Mapped[str] = mapped_column(String(120))
    name: Mapped[str] = mapped_column(String(120))
    url: Mapped[str] = mapped_column(String(300), index=True)
    branch: Mapped[str] = mapped_column(String(120), default="main")
    language: Mapped[str | None] = mapped_column(String(40), nullable=True)
    last_commit_sha: Mapped[str | None] = mapped_column(String(40), nullable=True)
    connection_status: Mapped[str] = mapped_column(String(32), default="unlinked")
    webhook_id: Mapped[int | None] = mapped_column(nullable=True)


class WebhookEvent(Base):
    __tablename__ = "webhook_events"
    id: Mapped[uuid.UUID] = pk()
    repository_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("repositories.id", ondelete="SET NULL"), nullable=True, index=True)
    delivery_id: Mapped[str] = mapped_column(String(64), unique=True)
    event_type: Mapped[str] = mapped_column(String(32))
    payload: Mapped[dict] = mapped_column(JsonType)
    processed: Mapped[bool] = mapped_column(Boolean, default=False)
    received_at: Mapped[datetime] = ts()
