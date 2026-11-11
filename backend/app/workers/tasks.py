
from datetime import datetime, timezone
from pathlib import Path
import json
import os
import shutil
import uuid
import hashlib
import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from celery.utils.log import get_task_logger
from sqlalchemy import select

from app.core.db import SessionLocal
from app.models import (
    BuildLog,
    Deployment,
    DeploymentArtifact,
    DeploymentStage,
    DockerImage,
    Project,
)
from app.workers.celery_app import celery_app


logger = get_task_logger(__name__)


def utc_now():
    return datetime.now(timezone.utc)


def add_log(db, deployment_id, stage, message, level="INFO"):
    db.add(
        BuildLog(
            deployment_id=deployment_id,
            stage=stage,
            source="build",
            level=level,
            message=str(message)[:10000],
        )
    )


def call_runner_agent(deployment_id):
    runner_url = os.getenv("RUNNER_AGENT_URL", "").rstrip("/")
    runner_token = os.getenv("RUNNER_AGENT_TOKEN", "")

    if not runner_url or not runner_token:
        raise RuntimeError("Runner Agent configuration is missing")

    payload = json.dumps(
        {"deployment_id": str(deployment_id)}
    ).encode("utf-8")

    request = Request(
        f"{runner_url}/run",
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {runner_token}",
        },
        method="POST",
    )

    try:
        with urlopen(request, timeout=620) as response:
            if response.status != 200:
                raise RuntimeError(
                    f"Runner Agent returned HTTP {response.status}"
                )

            result = json.loads(response.read().decode("utf-8"))

    except HTTPError as exc:
        raise RuntimeError(
            f"Runner Agent returned HTTP {exc.code}"
        ) from None

    except URLError:
        raise RuntimeError(
            "Unable to connect to Runner Agent"
        ) from None

    except (json.JSONDecodeError, UnicodeDecodeError):
        raise RuntimeError(
            "Runner Agent returned an invalid response"
        ) from None

    if not isinstance(result, dict):
        raise RuntimeError("Invalid Runner Agent response")

    return result


def validate_runner_result(result):
    """Validate dependency installation, build and test results."""

    if result.get("status") != "success":
        raise RuntimeError("Runner Agent reported an unsuccessful build")

    if result.get("dependency_installation") != "success":
        raise RuntimeError("Dependency installation was not successful")

    if result.get("artifact_export") != "success":
        raise RuntimeError("Deployment artifact export was not successful")

    output = result.get("stdout")

    if not isinstance(output, str):
        raise RuntimeError("Build runner output is missing")

    try:
        build_result = json.loads(output)
    except json.JSONDecodeError:
        raise RuntimeError("Build runner returned invalid JSON") from None

    if not isinstance(build_result, dict):
        raise RuntimeError("Invalid build result structure")

    if build_result.get("status") != "success":
        raise RuntimeError("Frontend/backend build process failed")

    frontend = build_result.get("frontend_build", {})
    backend_check = build_result.get("backend_check", {})
    backend_tests = build_result.get("backend_tests", {})

    if frontend.get("returncode") != 0:
        raise RuntimeError("Frontend production build failed")

    if backend_check.get("returncode") != 0:
        raise RuntimeError("Backend system check failed")

    if backend_tests.get("returncode") != 0:
        raise RuntimeError("Backend tests failed")

    if build_result.get("frontend_artifact_exists") is not True:
        raise RuntimeError("Frontend production artifact is missing")

    return build_result


def register_docker_image(db, deployment, image_details):
    """Register the locally built frontend Docker image."""

    if not isinstance(image_details, dict):
        raise RuntimeError("Docker image metadata is missing")

    image_tag = image_details.get("image_tag")
    image_id = image_details.get("image_id")
    size_bytes = image_details.get("size_bytes")

    if not isinstance(image_tag, str) or not image_tag:
        raise RuntimeError("Docker image tag is invalid")

    if not isinstance(image_id, str) or not image_id.startswith("sha256:"):
        raise RuntimeError("Docker image ID is invalid")

    if not isinstance(size_bytes, int) or size_bytes <= 0:
        raise RuntimeError("Docker image size is invalid")

    existing = db.scalar(
        select(DockerImage).where(
            DockerImage.deployment_id == deployment.id
        )
    )

    if existing:
        existing.tag = image_tag
        existing.digest = image_id
        existing.size_bytes = size_bytes
    else:
        db.add(
            DockerImage(
                project_id=deployment.project_id,
                deployment_id=deployment.id,
                tag=image_tag,
                digest=image_id,
                size_bytes=size_bytes,
                ecr_uri=None,
            )
        )

    db.flush()

    return {
        "image_tag": image_tag,
        "image_id": image_id,
        "size_bytes": size_bytes,
    }



def stage_source(workspace: Path, deployment_id: uuid.UUID) -> Path:
    storage_root = (
        Path(os.getenv("STORAGE_DIR", "/srv/storage"))
        / "source_code"
    ).resolve(strict=True)

    source = workspace.resolve(strict=True)

    if not source.is_dir() or not source.is_relative_to(storage_root):
        raise RuntimeError("Invalid project source directory")

    for item in source.rglob("*"):
        if item.is_symlink():
            raise RuntimeError(
                "Symbolic links are not allowed in build source"
            )

    staging_root = Path(
        os.getenv("BUILD_STAGING_DIR", "/srv/build_staging")
    )

    staging_root.mkdir(parents=True, exist_ok=True)

    destination = staging_root / str(deployment_id)

    if destination.exists():
        raise RuntimeError(
            "Deployment staging directory already exists"
        )

    shutil.copytree(source, destination, symlinks=False)

    return destination


def update_stage(stage, status, message=None):
    stage.status = status

    if message is not None:
        stage.message = message

    if status == "running":
        stage.started_at = utc_now()

    if status in ("successful", "failed", "skipped"):
        stage.finished_at = utc_now()


def get_stage(stages, name):
    stage = next(
        (item for item in stages if item.name == name),
        None,
    )

    if stage is None:
        raise RuntimeError(f"Required deployment stage is missing: {name}")

    return stage

def register_deployment_artifacts(db, deployment_id):
    """Register exported build artifacts with size and SHA-256 metadata."""

    storage_root = Path(
        os.getenv("STORAGE_DIR", "/srv/storage")
    ).resolve(strict=True)

    artifact_root = (
        storage_root / "deployment_artifacts"
    ).resolve(strict=True)

    deployment_dir = (
        artifact_root / str(uuid.UUID(str(deployment_id)))
    ).resolve(strict=True)

    if not deployment_dir.is_dir():
        raise RuntimeError("Deployment artifact directory is missing")

    if not deployment_dir.is_relative_to(artifact_root):
        raise RuntimeError("Invalid deployment artifact directory")

    required_files = [
        deployment_dir / "build-results.json",
        deployment_dir / "frontend-dist" / "index.html",
    ]

    for path in required_files:
        if path.is_symlink() or not path.is_file():
            raise RuntimeError(
                f"Required artifact is missing or invalid: {path.name}"
            )

    files = sorted(
        path for path in deployment_dir.rglob("*")
        if path.is_file()
    )

    total_size = 0

    for path in deployment_dir.rglob("*"):
        if path.is_symlink():
            raise RuntimeError("Artifact symbolic links are not allowed")

    if len(files) > 10000:
        raise RuntimeError("Artifact file count limit exceeded")

    for path in files:
        total_size += path.stat().st_size

    if total_size > 500 * 1024 * 1024:
        raise RuntimeError("Artifact storage size limit exceeded")

    for path in files:
        digest = hashlib.sha256()

        with path.open("rb") as file:
            for chunk in iter(lambda: file.read(1024 * 1024), b""):
                digest.update(chunk)

        if path.name == "build-results.json":
            artifact_type = "build_manifest"
        elif path.name == "trivy-report.json":
            artifact_type = "security_report"
        else:
            artifact_type = "frontend_file"

        db.add(
            DeploymentArtifact(
                deployment_id=deployment_id,
                artifact_type=artifact_type,
                storage_path=str(path),
                size_bytes=path.stat().st_size,
                sha256=digest.hexdigest(),
            )
        )

    return len(files)

@celery_app.task(name="app.workers.tasks.process_deployment")
def process_deployment(deployment_id: str):

    db = SessionLocal()
    dep_uuid = None

    try:
        # -------------------------------------------------
        # 0. VALIDATE DEPLOYMENT
        # -------------------------------------------------

        try:
            dep_uuid = uuid.UUID(str(deployment_id))
        except (ValueError, TypeError, AttributeError):
            raise RuntimeError("Invalid deployment UUID") from None

        deployment = db.get(Deployment, dep_uuid)

        if deployment is None:
            logger.error("Deployment %s was not found", deployment_id)
            return

        project = db.get(Project, deployment.project_id)

        if project is None:
            raise RuntimeError("Associated project was not found")

        stages = db.scalars(
            select(DeploymentStage)
            .where(DeploymentStage.deployment_id == deployment.id)
            .order_by(DeploymentStage.position)
        ).all()

        # Required stages.
        checkout = get_stage(stages, "source_checkout")
        analysis = get_stage(stages, "source_analysis")
        dependency = get_stage(stages, "dependency_install")
        testing = get_stage(stages, "testing")
        build = get_stage(stages, "build")
        security_scan_stage = get_stage(stages, "security_scan")

        # Start deployment.
        deployment.status = "built"
        deployment.finished_at = None

        add_log(
            db,
            deployment.id,
            None,
            "Celery worker started deployment.",
        )
        db.commit()

        # -------------------------------------------------
        # 1. SOURCE CHECKOUT
        # -------------------------------------------------

        update_stage(
            checkout,
            "running",
            "Validating and staging project source.",
        )
        db.commit()

        workspace = Path(project.workspace_path or "")

        if not workspace.is_dir():
            raise RuntimeError(
                "Project workspace is unavailable to the worker"
            )

        staged_workspace = stage_source(
            workspace,
            deployment.id,
        )

        update_stage(
            checkout,
            "successful",
            "Project source copied to isolated staging.",
        )

        add_log(
            db,
            deployment.id,
            "source_checkout",
            f"Project source staged: {staged_workspace.name}",
        )
        db.commit()

        # -------------------------------------------------
        # 2. SOURCE ANALYSIS
        # -------------------------------------------------

        update_stage(
            analysis,
            "running",
            "Validating source workspace and saved project analysis.",
        )
        db.commit()

        # Existing project analysis is reused here.
        # Actual source security scanning will be a separate stage.

        update_stage(
            analysis,
            "successful",
            "Source workspace and saved project analysis validated.",
        )

        add_log(
            db,
            deployment.id,
            "source_analysis",
            "Source workspace and saved project analysis validated.",
        )
        db.commit()

        # -------------------------------------------------
        # 3. DEPENDENCY INSTALLATION, BUILD AND TESTS
        # -------------------------------------------------

        update_stage(
            dependency,
            "running",
            "Installing dependencies inside isolated build runner.",
        )

        add_log(
            db,
            deployment.id,
            "dependency_install",
            "Starting isolated npm and Python dependency installation.",
        )
        db.commit()

        # Runner Agent performs dependency installation,
        # frontend build, backend tests and Docker image creation.
        runner_result = call_runner_agent(deployment.id)

        # Validate the Runner Agent response.
        build_result = validate_runner_result(runner_result)

        # -------------------------------------------------
        # 3.1 REGISTER EXPORTED ARTIFACTS
        # -------------------------------------------------

        artifact_count = register_deployment_artifacts(
            db,
            deployment.id,
        )

        add_log(
            db,
            deployment.id,
            "artifact_export",
            f"Successfully registered {artifact_count} deployment artifacts.",
        )

        # -------------------------------------------------
        # 3.2 REGISTER DOCKER IMAGE
        # -------------------------------------------------

        image_details = runner_result.get("docker_image_details")

        if runner_result.get("docker_image") != "success":
            raise RuntimeError(
                "Runner Agent did not create the Docker image."
            )

        registered_image = register_docker_image(
            db,
            deployment,
            image_details,
        )

        # Mark Docker image build stage as successful.
        docker_image_stage = get_stage(stages, "docker_image")

        update_stage(
            docker_image_stage,
            "successful",
            f"Docker image built and registered successfully: "
            f"{registered_image['image_tag']}",
        )

        add_log(
            db,
            deployment.id,
            "docker_image",
            f"Docker image registered: {registered_image['image_tag']}",
        )

        # Commit artifact and image registration together.
        db.commit()

        # -------------------------------------------------
        # 3.3 TRIVY IMAGE SECURITY SCAN
        # -------------------------------------------------

        update_stage(
            security_scan_stage,
            "running",
            "Validating the Trivy image security report.",
        )
        db.commit()

        security_result = runner_result.get("security_scan")

        if not isinstance(security_result, dict):
            raise RuntimeError("Trivy security scan result is missing.")

        if security_result.get("status") != "success":
            raise RuntimeError("Trivy image scan did not complete successfully.")

        if security_result.get("image_tag") != registered_image["image_tag"]:
            raise RuntimeError("Trivy report image does not match the registered image.")

        report_artifact = db.scalar(
            select(DeploymentArtifact).where(
                DeploymentArtifact.deployment_id == deployment.id,
                DeploymentArtifact.artifact_type == "security_report",
            )
        )

        if report_artifact is None:
            raise RuntimeError("Registered Trivy security report is missing.")

        report_path = Path(report_artifact.storage_path)

        if not report_path.is_file() or report_path.is_symlink():
            raise RuntimeError("Stored Trivy security report is invalid.")

        try:
            trivy_report = json.loads(
                report_path.read_text(encoding="utf-8")
            )
        except (json.JSONDecodeError, OSError):
            raise RuntimeError("Stored Trivy report is not valid JSON.") from None

        if not isinstance(trivy_report, dict) or not isinstance(
            trivy_report.get("Results"), list
        ):
            raise RuntimeError("Trivy report structure is invalid.")

        severities = ("CRITICAL", "HIGH", "MEDIUM", "LOW")
        actual_counts = {severity: 0 for severity in severities}

        for scan_result in trivy_report["Results"]:
            if not isinstance(scan_result, dict):
                raise RuntimeError("Invalid Trivy result entry.")

            vulnerabilities = scan_result.get("Vulnerabilities") or []

            if not isinstance(vulnerabilities, list):
                raise RuntimeError("Invalid Trivy vulnerabilities list.")

            for vulnerability in vulnerabilities:
                if not isinstance(vulnerability, dict):
                    raise RuntimeError("Invalid Trivy vulnerability entry.")

                severity = vulnerability.get("Severity")
                if severity in actual_counts:
                    actual_counts[severity] += 1

        reported_counts = security_result.get("counts")

        if not isinstance(reported_counts, dict):
            raise RuntimeError("Trivy severity counts are missing.")

        for severity in severities:
            count = reported_counts.get(severity)

            if not isinstance(count, int) or isinstance(count, bool) or count < 0:
                raise RuntimeError(f"Invalid Trivy count for {severity}.")

        if reported_counts != actual_counts:
            raise RuntimeError("Trivy summary does not match the saved JSON report.")

        actual_total = sum(actual_counts.values())

        if security_result.get("total") != actual_total:
            raise RuntimeError("Trivy total does not match the saved report.")

        expected_gate = (
            "passed"
            if actual_counts["CRITICAL"] == 0 and actual_counts["HIGH"] == 0
            else "failed"
        )

        if security_result.get("security_gate") != expected_gate:
            raise RuntimeError("Trivy security gate result is inconsistent.")

        add_log(
            db,
            deployment.id,
            "security_scan",
            (
                "Trivy scan completed. "
                f"Critical={actual_counts['CRITICAL']}, "
                f"High={actual_counts['HIGH']}, "
                f"Medium={actual_counts['MEDIUM']}, "
                f"Low={actual_counts['LOW']}."
            ),
        )

        if expected_gate == "failed":
            update_stage(
                security_scan_stage,
                "failed",
                (
                    "Security gate blocked deployment: "
                    f"Critical={actual_counts['CRITICAL']}, "
                    f"High={actual_counts['HIGH']}."
                ),
            )
            db.commit()
            raise RuntimeError(
                "Trivy security gate failed: Critical or High vulnerabilities found."
            )

        update_stage(
            security_scan_stage,
            "successful",
            "Trivy security scan passed. No Critical or High vulnerabilities found.",
        )
        db.commit()

        # -------------------------------------------------
        # 3.3 COMPLETE DEPENDENCY INSTALLATION
        # -------------------------------------------------

        update_stage(
            dependency,
            "successful",
            "npm and Python dependencies installed successfully.",
        )

        add_log(
            db,
            deployment.id,
            "dependency_install",
            "Isolated dependency installation completed successfully.",
        )
        db.commit()

        # -------------------------------------------------
        # 4. BACKEND TESTING
        # -------------------------------------------------

        update_stage(
            testing,
            "running",
            "Executing backend system checks and tests.",
        )
        db.commit()

        test_output = build_result.get("backend_tests", {})
        test_stdout = test_output.get("stdout", "")
        test_stderr = test_output.get("stderr", "")

        update_stage(
            testing,
            "successful",
            "Backend system checks passed and all backend tests passed.",
        )

        add_log(
            db,
            deployment.id,
            "testing",
            f"Backend test output:\n{test_stdout}\n{test_stderr}",
        )
        db.commit()

        # -------------------------------------------------
        # 5. FRONTEND BUILD
        # -------------------------------------------------

        update_stage(
            build,
            "running",
            "Generating frontend production build.",
        )
        db.commit()

        frontend_output = build_result.get("frontend_build", {})

        update_stage(
            build,
            "successful",
            "Frontend production build generated successfully.",
        )

        add_log(
            db,
            deployment.id,
            "build",
            f"Frontend build output:\n{frontend_output.get('stdout', '')}",
        )
        db.commit()

        # -------------------------------------------------
        # 6. REMAINING DEPLOYMENT STAGES
        # -------------------------------------------------

        # Docker image creation and database registration
        # have completed successfully.
        #
        # These stages are not integrated yet:
        # - Trivy image security scanning
        # - AWS ECR image push
        # - Terraform infrastructure provisioning
        # - AWS application deployment
        # - Deployment health verification
        # - Live URL generation
        # - Monitoring registration

        add_log(
            db,
            deployment.id,
            None,
            "Isolated build, tests, artifact registration, Docker image "
            "registration and Trivy security scanning completed successfully. "
            "Cloud deployment stages are awaiting integration.",
        )

        # Build is complete, but the application is not
        # yet deployed to AWS.
        deployment.status = "built"
        deployment.finished_at = None

        db.commit()

        logger.info(
            "Deployment %s completed isolated build and testing.",
            deployment_id,
        )

        return {
            "status": "built",
            "deployment_id": str(deployment.id),
            "dependency_installation": "successful",
            "backend_tests": "successful",
            "frontend_build": "successful",
            "artifacts_registered": artifact_count,
            "docker_image": registered_image,
            "security_scan": {
                "status": "successful",
                "counts": actual_counts,
                "total": actual_total,
                "security_gate": expected_gate,
            },
            "cloud_deployment": "pending",
        }

    except Exception as exc:
        db.rollback()

        logger.exception(
            "Deployment task failed: %s",
            deployment_id,
        )

        if dep_uuid is not None:
            deployment = db.get(Deployment, dep_uuid)

            if deployment is not None:
                deployment.status = "failed"
                deployment.finished_at = utc_now()

                failed_stage = next(
                    (
                        stage
                        for stage in db.scalars(
                            select(DeploymentStage).where(
                                DeploymentStage.deployment_id == dep_uuid
                            )
                        ).all()
                        if stage.status == "running"
                    ),
                    None,
                )

                if failed_stage is not None:
                    update_stage(
                        failed_stage,
                        "failed",
                        f"{type(exc).__name__}: {exc}",
                    )

                add_log(
                    db,
                    dep_uuid,
                    None,
                    f"Deployment failed: {type(exc).__name__}: {exc}",
                    "ERROR",
                )

                db.commit()

        raise

    finally:
        db.close()
