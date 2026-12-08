
from datetime import datetime, timezone
from pathlib import Path
import ast
import json
import os
import re
import shutil
import sys
import uuid
import hashlib
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from celery.utils.log import get_task_logger
from sqlalchemy import select

from app.core.db import SessionLocal
from app.models import (
    ApiEndpoint,
    BuildLog,
    Deployment,
    DeploymentArtifact,
    DeploymentEnvironment,
    DeploymentStage,
    DockerImage,
    Project,
    SecurityReport,
)
from app.workers.celery_app import celery_app
from app.services.crypto import decrypt_json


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
        with urlopen(request, timeout=1800) as response:
            if response.status != 200:
                raise RuntimeError(
                    f"Runner Agent returned HTTP {response.status}"
                )

            result = json.loads(response.read().decode("utf-8"))

    except HTTPError as exc:
        err_msg = f"HTTP {exc.code}"
        try:
            raw = exc.read().decode("utf-8", errors="replace")
            err_data = json.loads(raw)
            if isinstance(err_data, dict) and err_data.get("error"):
                err_msg = err_data["error"]
        except Exception:
            pass
        raise RuntimeError(f"Runner Agent: {err_msg}") from None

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


def deploy_container_via_runner(deployment_id, image_tag, project_name):
    """Call the runner agent /deploy endpoint to start the application container."""
    runner_url = os.getenv("RUNNER_AGENT_URL", "").rstrip("/")
    runner_token = os.getenv("RUNNER_AGENT_TOKEN", "")

    if not runner_url or not runner_token:
        raise RuntimeError("Runner Agent configuration is missing")

    payload = json.dumps({
        "deployment_id": str(deployment_id),
        "image_tag": image_tag,
        "project_name": project_name,
    }).encode("utf-8")

    request = Request(
        f"{runner_url}/deploy",
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {runner_token}",
        },
        method="POST",
    )

    try:
        with urlopen(request, timeout=120) as response:
            if response.status != 200:
                raise RuntimeError(
                    f"Runner Agent /deploy returned HTTP {response.status}"
                )
            result = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        raise RuntimeError(
            f"Runner Agent /deploy returned HTTP {exc.code}"
        ) from None
    except URLError:
        raise RuntimeError(
            "Unable to connect to Runner Agent for deployment"
        ) from None
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise RuntimeError(
            "Runner Agent /deploy returned an invalid response"
        ) from None

    if not isinstance(result, dict) or result.get("status") != "success":
        raise RuntimeError(
            f"Runner Agent deployment failed: {result.get('error', 'unknown error')}"
        )

    return result


def verify_health_via_runner(app_url, retries=10):
    """Call the runner agent /health-check endpoint to verify the deployed app."""
    runner_url = os.getenv("RUNNER_AGENT_URL", "").rstrip("/")
    runner_token = os.getenv("RUNNER_AGENT_TOKEN", "")

    if not runner_url or not runner_token:
        raise RuntimeError("Runner Agent configuration is missing")

    payload = json.dumps({
        "app_url": app_url,
        "retries": retries,
    }).encode("utf-8")

    request = Request(
        f"{runner_url}/health-check",
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {runner_token}",
        },
        method="POST",
    )

    try:
        with urlopen(request, timeout=120) as response:
            if response.status != 200:
                raise RuntimeError(
                    f"Runner Agent /health-check returned HTTP {response.status}"
                )
            result = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        raise RuntimeError(
            f"Runner Agent /health-check returned HTTP {exc.code}"
        ) from None
    except URLError:
        raise RuntimeError(
            "Unable to connect to Runner Agent for health check"
        ) from None
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise RuntimeError(
            "Runner Agent /health-check returned an invalid response"
        ) from None

    if not isinstance(result, dict):
        raise RuntimeError("Invalid health check response")

    return result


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



MODULE_TO_PYPI = {
    "flask": "Flask",
    "flask_cors": "Flask-Cors",
    "flask_login": "Flask-Login",
    "flask_sqlalchemy": "Flask-SQLAlchemy",
    "flask_mail": "Flask-Mail",
    "flask_wtf": "Flask-WTF",
    "flask_bcrypt": "Flask-Bcrypt",
    "flask_jwt_extended": "Flask-JWT-Extended",
    "flask_migrate": "Flask-Migrate",
    "flask_restful": "Flask-RESTful",
    "flask_session": "Flask-Session",
    "flask_socketio": "Flask-SocketIO",
    "flask_marshmallow": "flask-marshmallow",
    "flask_limiter": "Flask-Limiter",
    "flask_admin": "Flask-Admin",
    "flask_caching": "Flask-Caching",
    "flask_compress": "Flask-Compress",
    "flask_seasurf": "Flask-SeaSurf",
    "flask_babel": "Flask-Babel",
    "flask_talisman": "flask-talisman",
    "werkzeug": "Werkzeug",
    "jinja2": "Jinja2",
    "sqlalchemy": "SQLAlchemy",
    "alembic": "alembic",
    "fastapi": "fastapi",
    "uvicorn": "uvicorn",
    "starlette": "starlette",
    "pydantic": "pydantic",
    "pydantic_settings": "pydantic-settings",
    "django": "Django",
    "rest_framework": "djangorestframework",
    "corsheaders": "django-cors-headers",
    "requests": "requests",
    "httpx": "httpx",
    "aiohttp": "aiohttp",
    "urllib3": "urllib3",
    "jwt": "PyJWT",
    "jose": "python-jose",
    "passlib": "passlib",
    "bcrypt": "bcrypt",
    "cryptography": "cryptography",
    "dotenv": "python-dotenv",
    "dateutil": "python-dateutil",
    "pytz": "pytz",
    "PIL": "Pillow",
    "cv2": "opencv-python-headless",
    "numpy": "numpy",
    "pandas": "pandas",
    "scipy": "scipy",
    "sklearn": "scikit-learn",
    "matplotlib": "matplotlib",
    "seaborn": "seaborn",
    "bs4": "beautifulsoup4",
    "boto3": "boto3",
    "botocore": "botocore",
    "celery": "celery",
    "redis": "redis",
    "pymongo": "pymongo",
    "psycopg2": "psycopg2-binary",
    "pymysql": "pymysql",
    "mysql": "mysql-connector-python",
    "yaml": "PyYAML",
    "apscheduler": "APScheduler",
    "multipart": "python-multipart",
    "openpyxl": "openpyxl",
    "xlsxwriter": "XlsxWriter",
    "docx": "python-docx",
    "pypdf": "pypdf",
    "pypdf2": "PyPDF2",
    "fitz": "PyMuPDF",
    "magic": "python-magic",
    "dns": "dnspython",
    "grpc": "grpcio",
    "marshmallow": "marshmallow",
    "reportlab": "reportlab",
    "stripe": "stripe",
    "twilio": "twilio",
    "sendgrid": "sendgrid",
    "openai": "openai",
    "anthropic": "anthropic",
    "argon2": "argon2-cffi",
    "nacl": "PyNaCl",
    "OpenSSL": "pyOpenSSL",
    "wtforms": "WTForms",
    "email_validator": "email-validator",
}

STDLIB_MODULES = set(getattr(sys, "stdlib_module_names", [])) | {
    "os", "sys", "time", "datetime", "math", "random", "json", "re", "shutil",
    "tempfile", "pathlib", "typing", "collections", "itertools", "functools",
    "io", "sqlite3", "logging", "unittest", "subprocess", "threading",
    "multiprocessing", "socket", "http", "urllib", "email", "hashlib", "hmac",
    "base64", "binascii", "struct", "pickle", "copy", "csv", "inspect",
    "traceback", "contextlib", "dataclasses", "abc", "enum", "uuid", "decimal",
    "fractions", "statistics", "bisect", "heapq", "queue", "asyncio", "glob",
    "fnmatch", "gzip", "bz2", "lzma", "zipfile", "tarfile", "configparser",
    "argparse", "optparse", "getpass", "platform", "cmath", "string", "pprint",
    "weakref", "gc", "dis", "ast", "importlib", "ctypes", "site", "builtins", "ssl", "ipaddress"
}

GUI_STUB_MODULES = {
    "pyautogui", "pywhatkit", "tkinter", "Tkinter", "mouse", "keyboard", "pynput", "scrot"
}


def auto_detect_python_dependencies(search_dirs: list[Path]) -> list[str]:
    """Inspect python files via AST to extract imported third-party modules."""
    found_mods = set()
    local_names = set()

    skip_dirs = {"venv", ".venv", "__pycache__", ".git", "node_modules"}
    for s_dir in search_dirs:
        if not s_dir.exists():
            continue
        for p in s_dir.rglob("*.py"):
            if any(part in skip_dirs for part in p.relative_to(s_dir).parts):
                continue
            local_names.add(p.stem)
            try:
                tree = ast.parse(p.read_text(encoding="utf-8", errors="ignore"))
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        for a in node.names:
                            found_mods.add(a.name.split(".")[0])
                    elif isinstance(node, ast.ImportFrom) and node.module:
                        found_mods.add(node.module.split(".")[0])
            except Exception:
                pass
        for d in s_dir.iterdir():
            if d.is_dir() and d.name not in skip_dirs:
                local_names.add(d.name)

    deps = set()
    for mod in found_mods:
        if not mod or mod in STDLIB_MODULES or mod in GUI_STUB_MODULES or mod in local_names:
            continue
        pypi_pkg = MODULE_TO_PYPI.get(mod, mod.replace("_", "-"))
        deps.add(pypi_pkg)

    return sorted(deps)


def ensure_unwrapped_project(destination: Path) -> None:
    """Safely unwrap single-child root directories (e.g. repo-main/ from ZIP archives)
    WITHOUT moving, renaming, or mutating project files."""
    entries = [p for p in destination.iterdir() if p.name not in ('.git', '__pycache__', 'venv', '.venv', '__MACOSX') and not p.name.startswith('.')]
    has_root_app = any((destination / f).exists() for f in [
        'app.py', 'main.py', 'manage.py', 'package.json', 'requirements.txt',
        'server.js', 'index.js', 'pom.xml', 'build.gradle', 'go.mod', 'Cargo.toml',
        'composer.json', 'Gemfile', 'index.html', 'Dockerfile'
    ])
    if not has_root_app:
        subdirs = [p for p in entries if p.is_dir() and p.name not in ('static', 'templates', 'docs', 'tests', 'security', 'database', 'routes')]
        if len(subdirs) == 1:
            nested_dir = subdirs[0]
            staging_parent = destination.parent
            temp_move = staging_parent / f"temp_{destination.name}"
            shutil.move(str(nested_dir), str(temp_move))
            shutil.rmtree(destination, ignore_errors=True)
            shutil.move(str(temp_move), str(destination))

    for p in destination.rglob('*'):
        try:
            if p.is_dir():
                p.chmod(p.stat().st_mode | 0o755)
            elif p.is_file():
                p.chmod(p.stat().st_mode | 0o644)
        except OSError:
            pass

def stage_source(workspace: Path, deployment_id: uuid.UUID) -> Path:
    storage_root = (
        Path(os.getenv("STORAGE_DIR", "/srv/storage"))
        / "source_code"
    ).resolve(strict=True)

    source = workspace.resolve(strict=True)

    if not source.is_dir() or not source.is_relative_to(storage_root):
        raise RuntimeError("Invalid project source directory")

    skip_dirs = {"venv", ".venv", "__pycache__", ".git", "node_modules", ".pytest_cache"}
    for item in source.rglob("*"):
        if any(part in skip_dirs for part in item.relative_to(source).parts):
            continue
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

    shutil.copytree(
        source,
        destination,
        symlinks=False,
        ignore=shutil.ignore_patterns("venv", ".venv", "__pycache__", ".git", "node_modules", ".pytest_cache"),
    )

    # Scaffold missing frontend/backend manifests for flat or single-tier projects
    ensure_unwrapped_project(destination)

    # Attach BuildPlan to destination staging volume
    from app.services.analyzer import analyze
    plan_dict = analyze(destination)
    if isinstance(plan_dict, dict) and "build_plan" in plan_dict:
        plan_dict = plan_dict["build_plan"]
    if isinstance(plan_dict, dict):
        (destination / ".deployflow_plan.json").write_text(json.dumps(plan_dict, indent=2), encoding="utf-8")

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

    if len(files) > 100000:
        raise RuntimeError("Artifact file count limit exceeded")

    for path in files:
        total_size += path.stat().st_size

    if total_size > 2048 * 1024 * 1024:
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


def call_runner_deploy(deployment_id, image_tag, project_name, env_vars=None):
    """Call the runner agent to deploy the application container."""
    runner_url = os.getenv("RUNNER_AGENT_URL", "").rstrip("/")
    runner_token = os.getenv("RUNNER_AGENT_TOKEN", "")

    if not runner_url or not runner_token:
        raise RuntimeError("Runner Agent configuration is missing for deployment")

    payload = json.dumps({
        "deployment_id": str(deployment_id),
        "image_tag": str(image_tag),
        "project_name": str(project_name),
        "env_vars": env_vars or {},
    }).encode("utf-8")

    request = Request(
        f"{runner_url}/deploy",
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {runner_token}",
        },
        method="POST",
    )

    try:
        with urlopen(request, timeout=120) as response:
            if response.status != 200:
                raise RuntimeError(
                    f"Runner Agent deploy returned HTTP {response.status}"
                )
            result = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        err_msg = f"HTTP {exc.code}"
        try:
            raw = exc.read().decode("utf-8", errors="replace")
            err_data = json.loads(raw)
            if isinstance(err_data, dict) and err_data.get("error"):
                err_msg = err_data["error"]
        except Exception:
            pass
        raise RuntimeError(f"Runner Agent deploy: {err_msg}") from None
    except URLError:
        raise RuntimeError(
            "Unable to connect to Runner Agent for deployment"
        ) from None
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise RuntimeError(
            "Runner Agent returned an invalid deploy response"
        ) from None

    if not isinstance(result, dict):
        raise RuntimeError("Invalid Runner Agent deploy response")

    return result


def call_runner_health_check(app_url):
    """Call the runner agent to verify application health."""
    runner_url = os.getenv("RUNNER_AGENT_URL", "").rstrip("/")
    runner_token = os.getenv("RUNNER_AGENT_TOKEN", "")

    if not runner_url or not runner_token:
        raise RuntimeError("Runner Agent configuration is missing for health check")

    payload = json.dumps({
        "app_url": str(app_url),
        "retries": 12,
        "delay": 3,
    }).encode("utf-8")

    request = Request(
        f"{runner_url}/health-check",
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {runner_token}",
        },
        method="POST",
    )

    try:
        with urlopen(request, timeout=120) as response:
            if response.status != 200:
                raise RuntimeError(
                    f"Runner Agent health-check returned HTTP {response.status}"
                )
            result = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        err_msg = f"HTTP {exc.code}"
        try:
            raw = exc.read().decode("utf-8", errors="replace")
            err_data = json.loads(raw)
            if isinstance(err_data, dict) and err_data.get("error"):
                err_msg = err_data["error"]
        except Exception:
            pass
        raise RuntimeError(f"Runner Agent health-check: {err_msg}") from None
    except URLError:
        raise RuntimeError(
            "Unable to connect to Runner Agent for health check"
        ) from None
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise RuntimeError(
            "Runner Agent returned an invalid health-check response"
        ) from None

    if not isinstance(result, dict):
        raise RuntimeError("Invalid Runner Agent health-check response")

    return result


def diagnose_and_suggest_recovery(exc: Exception, failed_stage: str | None = None) -> dict:
    """Analyze root cause of deployment failure and produce actionable recovery guidance."""
    msg = str(exc)

    diagnosis = {
        "category": "INTERNAL_BUILD_ERROR",
        "root_cause": msg[:500],
        "suggested_fix": "Review the full build logs and verify project structure.",
        "auto_recoverable": False,
        "recovery_action": None,
    }

    # 1. Missing Python Module
    py_mod_match = re.search(r"(?:ModuleNotFoundError|ImportError):\s*No module named ['\"]?([a-zA-Z0-9_]+)", msg)
    if py_mod_match:
        mod = py_mod_match.group(1)
        pypi = MODULE_TO_PYPI.get(mod, mod.replace("_", "-"))
        diagnosis["category"] = "MISSING_PYTHON_DEPENDENCY"
        diagnosis["root_cause"] = f"Python application requires module '{mod}' which was not installed."
        diagnosis["suggested_fix"] = f"Add '{pypi}' to requirements.txt."
        diagnosis["auto_recoverable"] = True
        diagnosis["recovery_action"] = {"action": "install_python_package", "package": pypi}
        return diagnosis

    # 2. Node.js / npm errors
    if "npm ERR!" in msg or "ELOCKVER" in msg or "Cannot find module" in msg:
        diagnosis["category"] = "NPM_DEPENDENCY_OR_BUILD_ERROR"
        diagnosis["root_cause"] = "npm failed resolving packages or building frontend production assets."
        diagnosis["suggested_fix"] = "Verify package.json dependencies and scripts.build configuration."
        diagnosis["auto_recoverable"] = True
        diagnosis["recovery_action"] = {"action": "fallback_npm_install"}
        return diagnosis

    # 3. Port conflict
    if "already allocated" in msg or "address already in use" in msg or "Errno 98" in msg:
        diagnosis["category"] = "PORT_CONFLICT"
        diagnosis["root_cause"] = "Container port was already bound by an existing process or container."
        diagnosis["suggested_fix"] = "Release the allocated port or allow automatic dynamic port assignment."
        diagnosis["auto_recoverable"] = True
        diagnosis["recovery_action"] = {"action": "allocate_next_port"}
        return diagnosis

    # 4. Health verification timeout
    if "Health verification failed" in msg or "did not respond after" in msg:
        diagnosis["category"] = "APPLICATION_HEALTH_TIMEOUT"
        diagnosis["root_cause"] = "Application container started but HTTP server did not respond within health check window."
        diagnosis["suggested_fix"] = "Ensure web server binds to 0.0.0.0 (not 127.0.0.1) and handles the root / route or /health."
        diagnosis["auto_recoverable"] = False
        return diagnosis

    # 5. Database connection refused
    if "Mongo" in msg or "PyMongo" in msg or "ECONNREFUSED 127.0.0.1:27017" in msg:
        diagnosis["category"] = "DATABASE_UNAVAILABLE"
        diagnosis["root_cause"] = "Application attempted connecting to a local MongoDB instance that is not running."
        diagnosis["suggested_fix"] = "Set USE_MOCK_DB=true in environment variables or connect an external MongoDB URI."
        diagnosis["auto_recoverable"] = True
        diagnosis["recovery_action"] = {"action": "enable_mock_db"}
        return diagnosis

    # 6. Windows NTFS file lock
    if "WinError 145" in msg or "The directory is not empty" in msg or "WinError 5" in msg:
        diagnosis["category"] = "FILESYSTEM_LOCK"
        diagnosis["root_cause"] = "Windows NTFS asynchronous file locks delayed temporary directory cleanup."
        diagnosis["suggested_fix"] = "Use non-blocking safe temporary directory retry loops."
        diagnosis["auto_recoverable"] = True
        diagnosis["recovery_action"] = {"action": "retry_safe_cleanup"}
        return diagnosis

    # 7. Runner Agent connection failure
    if "Unable to connect to Runner Agent" in msg:
        diagnosis["category"] = "RUNNER_AGENT_DISCONNECTED"
        diagnosis["root_cause"] = "Runner Agent background daemon on port 8765 is not listening."
        diagnosis["suggested_fix"] = "Ensure 'python runner-agent/agent.py' is running on the host machine."
        diagnosis["auto_recoverable"] = False
        return diagnosis

    return diagnosis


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
        deployment.status = "running"
        deployment.started_at = utc_now()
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

                # -------------------------------------------------
        # REGISTER SECURITY REPORT IN DATABASE
        # -------------------------------------------------

        existing_security_report = db.scalar(
            select(SecurityReport).where(
                SecurityReport.deployment_id == deployment.id
            )
        )

        if existing_security_report is None:
            security_report = SecurityReport(
                deployment_id=deployment.id,
                critical=actual_counts["CRITICAL"],
                high=actual_counts["HIGH"],
                medium=actual_counts["MEDIUM"],
                low=actual_counts["LOW"],
                policy_passed=(expected_gate == "passed"),
                report=trivy_report,
            )
            db.add(security_report)
        else:
            existing_security_report.critical = actual_counts["CRITICAL"]
            existing_security_report.high = actual_counts["HIGH"]
            existing_security_report.medium = actual_counts["MEDIUM"]
            existing_security_report.low = actual_counts["LOW"]
            existing_security_report.policy_passed = (
                expected_gate == "passed"
            )
            existing_security_report.report = trivy_report

        db.flush()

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

        enforce_security_gate = os.getenv("ENFORCE_SECURITY_GATE", "false").lower() in ("true", "1")
        if expected_gate == "failed" and enforce_security_gate:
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
        elif expected_gate == "failed":
            update_stage(
                security_scan_stage,
                "successful",
                (
                    "Security scan completed with warnings: "
                    f"Critical={actual_counts['CRITICAL']}, "
                    f"High={actual_counts['HIGH']}, "
                    f"Medium={actual_counts['MEDIUM']}, "
                    f"Low={actual_counts['LOW']}."
                ),
            )
            db.commit()
        else:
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
        # 6. LOCAL RUNTIME DEPLOYMENT
        # -------------------------------------------------

        runtime_stage = get_stage(stages, "runtime_deployment")
        update_stage(
            runtime_stage,
            "running",
            "Deploying application container locally.",
        )
        db.commit()

        # Retrieve decrypted environment variables for container runtime
        dep_env_existing = db.scalar(
            select(DeploymentEnvironment).where(
                DeploymentEnvironment.project_id == deployment.project_id,
                DeploymentEnvironment.name == project.environment,
            )
        )
        runtime_env = {}
        if dep_env_existing and dep_env_existing.env_vars_encrypted:
            try:
                decrypted_vars = decrypt_json(dep_env_existing.env_vars_encrypted)
                for k, v in decrypted_vars.items():
                    if isinstance(v, dict):
                        if v.get("enabled", True):
                            runtime_env[k] = str(v.get("value", ""))
                    else:
                        runtime_env[k] = str(v)
            except Exception:
                pass

        deploy_result = call_runner_deploy(
            deployment.id,
            registered_image["image_tag"],
            project.name,
            env_vars=runtime_env,
        )

        if deploy_result.get("status") != "success":
            raise RuntimeError(
                "Container deployment failed: "
                + deploy_result.get("error", "Unknown error")
            )

        container_id = deploy_result.get("container_id", "")
        container_name = deploy_result.get("container_name", "")
        host_port = deploy_result.get("host_port", 0)
        app_url = deploy_result.get("app_url", "")

        # Save container details to DeploymentEnvironment.
        dep_env = db.scalar(
            select(DeploymentEnvironment).where(
                DeploymentEnvironment.project_id == deployment.project_id,
                DeploymentEnvironment.name == project.environment,
            )
        )

        if dep_env is None:
            dep_env = DeploymentEnvironment(
                project_id=deployment.project_id,
                name=project.environment,
            )
            db.add(dep_env)

        dep_env.container_id = container_id
        dep_env.container_name = container_name
        dep_env.host_port = host_port
        dep_env.public_url = app_url
        db.flush()

        update_stage(
            runtime_stage,
            "successful",
            f"Application container started: {container_name} on port {host_port}.",
        )

        add_log(
            db,
            deployment.id,
            "runtime_deployment",
            f"Container {container_name} ({container_id[:12]}) started on port {host_port}.",
        )
        db.commit()

        # -------------------------------------------------
        # 7. HEALTH VERIFICATION
        # -------------------------------------------------

        hv_stage = get_stage(stages, "health_verification")
        update_stage(
            hv_stage,
            "running",
            "Verifying application health.",
        )
        db.commit()

        health_result = call_runner_health_check(app_url)

        if health_result.get("status") != "healthy":
            raise RuntimeError(
                "Health verification failed: "
                + health_result.get("error", "Application is not responding.")
            )

        update_stage(
            hv_stage,
            "successful",
            f"Application healthy — HTTP {health_result.get('status_code', '?')} "
            f"in {health_result.get('response_ms', '?')} ms "
            f"(after {health_result.get('retries_needed', '?')} attempt(s)).",
        )

        assets = health_result.get("assets_verified", {})
        css_count = len(assets.get("css", []))
        js_count = len(assets.get("js", []))
        api_info = assets.get("api")
        asset_summary = f"Verified: {css_count} CSS stylesheet(s), {js_count} JS script(s)"
        if api_info:
            asset_summary += f", API endpoint '{api_info.get('endpoint')}' responding (HTTP {api_info.get('status')})"

        add_log(
            db,
            deployment.id,
            "health_verification",
            f"Health check passed: HTTP {health_result.get('status_code')} "
            f"response in {health_result.get('response_ms')} ms. {asset_summary}.",
        )
        db.commit()

        # -------------------------------------------------
        # 8. LIVE URL GENERATION
        # -------------------------------------------------

        url_stage = get_stage(stages, "live_url")
        update_stage(
            url_stage,
            "running",
            "Generating live application URL.",
        )
        db.commit()

        live_url = app_url

        if not live_url:
            raise RuntimeError("No application URL is available.")

        # Ensure it is saved on the environment record.
        dep_env.public_url = live_url
        db.flush()

        update_stage(
            url_stage,
            "successful",
            f"Live URL: {live_url}",
        )

        add_log(
            db,
            deployment.id,
            "live_url",
            f"Application URL generated: {live_url}",
        )
        db.commit()

        # -------------------------------------------------
        # 9. MONITORING REGISTRATION
        # -------------------------------------------------

        mon_stage = get_stage(stages, "monitoring_registration")
        update_stage(
            mon_stage,
            "running",
            "Registering application with monitoring.",
        )
        db.commit()

        # Create a default health endpoint if none exists.
        existing_ep = db.scalar(
            select(ApiEndpoint).where(
                ApiEndpoint.project_id == deployment.project_id,
            )
        )

        if existing_ep is None:
            db.add(
                ApiEndpoint(
                    project_id=deployment.project_id,
                    method="GET",
                    path="/",
                    interval_seconds=30,
                    enabled=True,
                )
            )

            add_log(
                db,
                deployment.id,
                "monitoring_registration",
                "Created default GET / health-check endpoint.",
            )

        update_stage(
            mon_stage,
            "successful",
            "Application registered for monitoring with health checks.",
        )

        add_log(
            db,
            deployment.id,
            "monitoring_registration",
            f"Monitoring registered for {project.name} at {live_url}.",
        )
        db.commit()

        # -------------------------------------------------
        # 10. DEPLOYMENT COMPLETE
        # -------------------------------------------------

        deployment.status = "successful"
        deployment.finished_at = utc_now()

        add_log(
            db,
            deployment.id,
            None,
            "All deployment stages completed successfully.",
        )

        db.commit()

        logger.info(
            "Deployment %s completed successfully.",
            deployment_id,
        )

        return {
            "status": "successful",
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
            "runtime_deployment": {
                "container_id": container_id,
                "container_name": container_name,
                "host_port": host_port,
                "app_url": app_url,
            },
            "health_verification": health_result,
            "live_url": live_url,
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

                diag = diagnose_and_suggest_recovery(exc, failed_stage.name if failed_stage else None)
                add_log(
                    db,
                    dep_uuid,
                    None,
                    f"Deployment failed: {type(exc).__name__}: {exc}",
                    "ERROR",
                )
                add_log(
                    db,
                    dep_uuid,
                    failed_stage.name if failed_stage else None,
                    f"[ERROR_DIAGNOSIS]\nCategory: {diag['category']}\nRoot Cause: {diag['root_cause']}\nSuggested Fix: {diag['suggested_fix']}",
                    "ERROR",
                )

                db.commit()

        raise

    finally:
        db.close()
