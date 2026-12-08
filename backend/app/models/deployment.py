import uuid
from datetime import datetime

from sqlalchemy import BigInteger, Boolean, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, JsonType, pk, ts, ts_null


class Deployment(Base):
    __tablename__ = "deployments"
    id: Mapped[uuid.UUID] = pk()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    trigger: Mapped[str] = mapped_column(String(20), default="manual")  # manual|webhook|upload|rollback
    mode: Mapped[str] = mapped_column(String(12), default="docker")  # docker|aws
    skip_tests: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    commit_sha: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_at: Mapped[datetime] = ts()
    started_at: Mapped[datetime | None] = ts_null()
    finished_at: Mapped[datetime | None] = ts_null()
    __table_args__ = (UniqueConstraint("project_id", "version"),)



class DeploymentArtifact(Base):
    __tablename__ = "deployment_artifacts"

    id: Mapped[uuid.UUID] = pk()

    deployment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("deployments.id", ondelete="CASCADE"),
        index=True,
    )

    artifact_type: Mapped[str] = mapped_column(String(32))
    storage_path: Mapped[str] = mapped_column(Text)
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))

    created_at: Mapped[datetime] = ts()


class DeploymentStage(Base):
    __tablename__ = "deployment_stages"
    id: Mapped[uuid.UUID] = pk()
    deployment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("deployments.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(12), default="pending")  # pending|running|successful|failed|skipped
    message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = ts_null()
    finished_at: Mapped[datetime | None] = ts_null()


class BuildLog(Base):
    __tablename__ = "build_logs"
    id: Mapped[uuid.UUID] = pk()
    deployment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("deployments.id", ondelete="CASCADE"), index=True)
    stage: Mapped[str | None] = mapped_column(String(40), nullable=True)
    source: Mapped[str] = mapped_column(String(16), default="build")  # build|jenkins|docker|app|deploy
    level: Mapped[str] = mapped_column(String(10), default="INFO")
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = ts()


class DockerImage(Base):
    __tablename__ = "docker_images"
    id: Mapped[uuid.UUID] = pk()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    deployment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("deployments.id", ondelete="CASCADE"), unique=True)
    ecr_uri: Mapped[str | None] = mapped_column(String(300), nullable=True)
    tag: Mapped[str] = mapped_column(String(100))
    digest: Mapped[str | None] = mapped_column(String(100), nullable=True)
    size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    created_at: Mapped[datetime] = ts()


class SecurityReport(Base):
    __tablename__ = "security_reports"
    id: Mapped[uuid.UUID] = pk()
    deployment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("deployments.id", ondelete="CASCADE"), index=True)
    critical: Mapped[int] = mapped_column(Integer, default=0)
    high: Mapped[int] = mapped_column(Integer, default=0)
    medium: Mapped[int] = mapped_column(Integer, default=0)
    low: Mapped[int] = mapped_column(Integer, default=0)
    policy_passed: Mapped[bool] = mapped_column(Boolean, default=False)
    report: Mapped[dict | None] = mapped_column(JsonType, nullable=True)
    created_at: Mapped[datetime] = ts()


class InfrastructureResource(Base):
    __tablename__ = "infrastructure_resources"
    id: Mapped[uuid.UUID] = pk()
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("projects.id", ondelete="SET NULL"), nullable=True, index=True)
    resource_type: Mapped[str] = mapped_column(String(32))
    resource_id: Mapped[str] = mapped_column(String(120))
    region: Mapped[str | None] = mapped_column(String(32), nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="unknown")
    meta: Mapped[dict | None] = mapped_column(JsonType, nullable=True)
    created_at: Mapped[datetime] = ts()


class DeploymentEnvironment(Base):
    __tablename__ = "deployment_environments"
    id: Mapped[uuid.UUID] = pk()
    project_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(16), default="dev")
    port: Mapped[int] = mapped_column(Integer, default=8000)
    cpu_limit: Mapped[float] = mapped_column(default=0.5)
    memory_limit_mb: Mapped[int] = mapped_column(Integer, default=256)
    restart_policy: Mapped[str] = mapped_column(String(24), default="unless-stopped")
    env_vars_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    public_url: Mapped[str | None] = mapped_column(String(300), nullable=True)
    container_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    container_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    host_port: Mapped[int | None] = mapped_column(Integer, nullable=True)
    __table_args__ = (UniqueConstraint("project_id", "name"),)
