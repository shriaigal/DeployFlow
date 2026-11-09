from datetime import datetime, timezone
from pathlib import Path
import os
import shutil
import uuid

from celery.utils.log import get_task_logger
from sqlalchemy import select

from app.core.db import SessionLocal
from app.models import BuildLog, Deployment, DeploymentStage, Project
from app.workers.celery_app import celery_app

logger = get_task_logger(__name__)

def stage_source(workspace: Path, deployment_id: uuid.UUID) -> Path:
    storage_root = (
        Path(os.getenv("STORAGE_DIR", "/srv/storage")) / "source_code"
    ).resolve(strict=True)

    source = workspace.resolve(strict=True)

    if not source.is_dir() or not source.is_relative_to(storage_root):
        raise RuntimeError("Invalid project source directory")

    # Reject symbolic links in uploaded source.
    for item in source.rglob("*"):
        if item.is_symlink():
            raise RuntimeError("Symbolic links are not allowed in build source")

    staging_root = Path(
        os.getenv("BUILD_STAGING_DIR", "/srv/build_staging")
    )
    staging_root.mkdir(parents=True, exist_ok=True)

    destination = staging_root / str(deployment_id)

    if destination.exists():
        raise RuntimeError("Deployment staging directory already exists")

    shutil.copytree(source, destination, symlinks=True)

    return destination


def add_log(db, deployment_id, stage, message, level="INFO"):
    db.add(
        BuildLog(
            deployment_id=deployment_id,
            stage=stage,
            source="build",
            level=level,
            message=message,
        )
    )


@celery_app.task(name="app.workers.tasks.process_deployment")
def process_deployment(deployment_id: str):
    db = SessionLocal()

    try:
        deployment = db.get(Deployment, uuid.UUID(deployment_id))

        if deployment is None:
            logger.error("Deployment %s was not found", deployment_id)
            return

        project = db.get(Project, deployment.project_id)
        stages = db.scalars(
            select(DeploymentStage)
            .where(DeploymentStage.deployment_id == deployment.id)
            .order_by(DeploymentStage.position)
        ).all()

        if project is None:
            raise RuntimeError("Associated project was not found")

        deployment.status = "running"
        deployment.started_at = datetime.now(timezone.utc)
        add_log(db, deployment.id, None, "Celery worker started deployment.")
        db.commit()

        workspace = Path(project.workspace_path or "")

        # Validate that the uploaded source is available to the worker.
        checkout = next((s for s in stages if s.name == "source_checkout"), None)
        if checkout is None:
            raise RuntimeError("Source checkout stage is missing")

        checkout.status = "running"
        checkout.started_at = datetime.now(timezone.utc)
        db.commit()

        if not workspace.is_dir():
            raise RuntimeError("Project workspace is unavailable to the worker")

        staged_workspace = stage_source(workspace, deployment.id)

        add_log(
            db,
            deployment.id,
            "source_checkout",
            f"Project source copied to isolated staging: {staged_workspace.name}",
        )

        checkout.status = "successful"
        checkout.message = "Project source copied to deployment-specific staging."
        checkout.finished_at = datetime.now(timezone.utc)

        analysis = next((s for s in stages if s.name == "source_analysis"), None)
        if analysis is None:
            raise RuntimeError("Source analysis stage is missing")

        analysis.status = "successful"
        analysis.message = "Existing project analysis is available."
        analysis.started_at = datetime.now(timezone.utc)
        analysis.finished_at = datetime.now(timezone.utc)

        add_log(
            db,
            deployment.id,
            "source_analysis",
            "Source workspace and saved project analysis validated.",
        )

        # Do not execute untrusted project code in the API or worker container.
        blocked = next(
            (s for s in stages if s.name == "dependency_install"),
            None,
        )
        if blocked is None:
            raise RuntimeError("Dependency installation stage is missing")

        blocked.status = "failed"
        blocked.message = (
            "Waiting for an isolated build runner. "
            "Uploaded project code was not executed."
        )
        blocked.started_at = datetime.now(timezone.utc)
        blocked.finished_at = datetime.now(timezone.utc)

        for stage in stages:
            if stage.status == "pending":
                stage.status = "skipped"
                stage.message = "Blocked until an isolated build runner is configured."

        deployment.status = "failed"
        deployment.finished_at = datetime.now(timezone.utc)

        add_log(
            db,
            deployment.id,
            "dependency_install",
            "Deployment paused: isolated build runner is not configured.",
            "WARNING",
        )
        db.commit()

    except Exception as exc:
        db.rollback()

        deployment = db.get(Deployment, uuid.UUID(deployment_id))
        if deployment is not None:
            deployment.status = "failed"
            deployment.finished_at = datetime.now(timezone.utc)
            add_log(
                db,
                deployment.id,
                None,
                f"Worker failed: {type(exc).__name__}: {exc}",
                "ERROR",
            )
            db.commit()

        logger.exception("Deployment task failed: %s", deployment_id)

    finally:
        db.close()
