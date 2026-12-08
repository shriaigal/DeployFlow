import contextlib
import hmac
import ipaddress
import json
import os
import re
import socket
import subprocess
import time
import traceback
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.request import urlopen, Request
from urllib.error import URLError, HTTPError
import shutil
import tempfile
from pathlib import Path


@contextlib.contextmanager
def safe_temporary_directory(prefix="deployflow-"):
    """
    Windows-safe temporary directory context manager.
    Guarantees that WinError 145 ('The directory is not empty') or WinError 5 ('Access is denied')
    caused by asynchronous Windows NTFS file locks or Docker bind-mount permissions
    never crashes the deployment pipeline.
    """
    temp_root = Path("D:/MCA 3sem Project/DeployFlow/storage/temp")
    temp_root.mkdir(parents=True, exist_ok=True)
    temp_dir = tempfile.mkdtemp(prefix=prefix, dir=str(temp_root))
    try:
        yield temp_dir
    finally:
        def _remove_readonly(func, path, exc_info):
            import stat
            try:
                os.chmod(path, stat.S_IWRITE)
                func(path)
            except Exception:
                pass

        for _ in range(5):
            try:
                if not os.path.exists(temp_dir):
                    break
                shutil.rmtree(temp_dir, onerror=_remove_readonly)
                break
            except Exception:
                time.sleep(0.5)
        try:
            if os.path.exists(temp_dir):
                shutil.rmtree(temp_dir, ignore_errors=True)
        except Exception:
            pass


# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

HOST = "0.0.0.0"
PORT = 8765

IMAGE = "deployflow-build-runner:latest"
STAGING_VOLUME = "deployflow_build_staging"
STORAGE_VOLUME = "deployflow_storage"

TOKEN = os.environ.get("DEPLOYFLOW_RUNNER_TOKEN", "")
if not TOKEN:
    _env_file = Path(__file__).resolve().parent.parent / ".env"
    if _env_file.exists():
        with open(_env_file, "r", encoding="utf-8") as _f:
            for _line in _f:
                _line = _line.strip()
                if _line.startswith("DEPLOYFLOW_RUNNER_TOKEN="):
                    TOKEN = _line.split("=", 1)[1].strip().strip('"').strip("'")
                    break

MAX_BODY = 1024
MAX_OUTPUT = 100_000

PREPARE_TIMEOUT = 120
RUN_TIMEOUT = 1200

run_lock = threading.Lock()


# --------------------------------------------------
# DEPLOYMENT VOLUMES
# --------------------------------------------------

def volume_names(deployment_id):
    deployment_id = str(uuid.UUID(deployment_id))

    return {
        "source": f"deployflow-src-{deployment_id}",
        "npm": f"deployflow-npm-deps-{deployment_id}",
        "python": f"deployflow-python-deps-{deployment_id}",
        "artifacts": f"deployflow-artifacts-{deployment_id}",
    }
def inspect_volume(name):
    pattern = (
        r"deployflow-(src|npm-deps|python-deps|artifacts)-"
        r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-"
        r"[0-9a-f]{4}-[0-9a-f]{12}"
    )

    if not re.fullmatch(pattern, name):
        raise ValueError("Invalid deployment volume name")

    # Check whether the Docker volume already exists
    result = subprocess.run(
        ["docker", "volume", "inspect", name],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
        shell=False,
    )

    # Create the volume if it does not exist
    if result.returncode != 0:
        create_result = subprocess.run(
            ["docker", "volume", "create", name],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
            shell=False,
        )

        if create_result.returncode != 0:
            raise RuntimeError(
                f"Failed to create deployment volume: {name}"
            )

    return name


def inspect_staging_volume():
    result = subprocess.run(
        ["docker", "volume", "inspect", STAGING_VOLUME],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
        shell=False,
    )

    if result.returncode != 0:
        raise RuntimeError("Deployment staging volume is unavailable")


# --------------------------------------------------
# SOURCE VOLUME INITIALIZATION
# --------------------------------------------------

def initialize_source_volume(source_volume):
    command = [
        "docker", "run",
        "--rm",
        "--pull=never",
        "--network", "none",
        "--read-only",
        "--user", "0:0",
        "--cap-drop", "ALL",
        "--cap-add", "CHOWN",
        "--security-opt", "no-new-privileges",
        "--mount",
        f"type=volume,source={source_volume},target=/input",
        "--entrypoint", "sh",
        IMAGE,
        "-c",
        "chown 10001:10001 /input",
    ]

    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
        shell=False,
    )

    if result.returncode != 0:
        raise RuntimeError("Source volume initialization failed")


def initialize_artifacts_volume(artifacts_volume):
    command = [
        "docker", "run",
        "--rm",
        "--pull=never",
        "--network", "none",
        "--read-only",
        "--user", "0:0",
        "--cap-drop", "ALL",
        "--cap-add", "CHOWN",
        "--cap-add", "FOWNER",
        "--security-opt", "no-new-privileges",
        "--mount",
        f"type=volume,source={artifacts_volume},target=/artifacts",
        "--entrypoint", "sh",
        IMAGE,
        "-c",
        "chown 10001:10001 /artifacts && chmod 700 /artifacts",
    ]

    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
        shell=False,
    )

    if result.returncode != 0:
        raise RuntimeError("Artifact volume initialization failed")


def initialize_dependency_volumes(npm_volume, python_volume):
    command = [
        "docker", "run",
        "--rm",
        "--pull=never",
        "--network", "none",
        "--read-only",
        "--user", "0:0",
        "--cap-drop", "ALL",
        "--cap-add", "CHOWN",
        "--security-opt", "no-new-privileges",
        "--mount",
        f"type=volume,source={npm_volume},target=/npm",
        "--mount",
        f"type=volume,source={python_volume},target=/python",
        "--entrypoint", "sh",
        IMAGE,
        "-c",
        "chown 10001:10001 /npm /python",
    ]

    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
        shell=False,
    )

    if result.returncode != 0:
        raise RuntimeError("Dependency volume initialization failed")


def install_deployment_dependencies(deployment_id, volumes):

    command = [
        "docker", "run",
        "--rm",
        "--pull=never",
        "--network", "deployflow_dependency_internal",
        "--read-only",
        "--user", "10001:10001",

        "--memory", "4g",
        "--cpus", "2",
        "--pids-limit", "128",

        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges",

        "--tmpfs", "/tmp:size=1g,noexec,nosuid",

        "--mount",
        f"type=volume,source={STAGING_VOLUME},target=/staging,readonly",

        "--mount",
        f"type=volume,source={volumes['npm']},target=/npm",

        "--mount",
        f"type=volume,source={volumes['python']},target=/python",

        "--entrypoint", "python",
        IMAGE,
        "/home/builder/dependency_installer.py",
        deployment_id,
    ]

    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=1800,
        check=False,
        shell=False,
    )

    if result.returncode != 0:
        raise RuntimeError(
            "Dependency installation failed: "
            + result.stderr[-MAX_OUTPUT:]
        )

    if "DEPENDENCY_INSTALLATION_SUCCESS" not in result.stdout:
        raise RuntimeError("Dependency installation was not confirmed")

    return result.stdout[-MAX_OUTPUT:]

# --------------------------------------------------
# AUTOMATIC SOURCE PREPARATION
# --------------------------------------------------

def prepare_deployment_source(deployment_id, source_volume):

    command = [
        "docker", "run",
        "--rm",
        "--pull=never",
        "--network", "none",
        "--read-only",
        "--user", "10001:10001",
        "--memory", "1g",
        "--cpus", "2",
        "--pids-limit", "128",
        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges",
        "--mount",
        f"type=volume,source={STAGING_VOLUME},target=/staging,readonly",
        "--mount",
        f"type=volume,source={source_volume},target=/input",
        "--entrypoint", "python",
        IMAGE,
        "/home/builder/runner.py",
        "prepare-source",
        str(uuid.UUID(deployment_id)),
    ]

    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=PREPARE_TIMEOUT,
        check=False,
        shell=False,
    )

    if result.returncode != 0:
        raise RuntimeError(
            "Deployment source preparation failed. "
            f"Exit code: {result.returncode}. "
            f"STDOUT: {result.stdout[-5000:]}. "
            f"STDERR: {result.stderr[-5000:]}"
        )

    if "SOURCE_PREPARATION_SUCCESS" not in result.stdout:
        raise RuntimeError("Source preparation was not confirmed")

    return result.stdout


# --------------------------------------------------
# ISOLATED BUILD EXECUTION
# --------------------------------------------------

def run_build_container(volumes):

    command = [
        "docker", "run",
        "--rm",
        "--pull=never",
        "--network", "none",
        "--read-only",
        "--user", "10001:10001",

        "--memory", "4g",
        "--cpus", "2",
        "--pids-limit", "128",

        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges",

        "--tmpfs", "/tmp:size=1g,noexec,nosuid",
        "--tmpfs",
        "/workspace:size=2g,uid=10001,gid=10001,mode=0700,exec",

        "--mount",
        f"type=volume,source={volumes['source']},target=/input,readonly",

        "--mount",
        f"type=volume,source={volumes['npm']},target=/npm,readonly",

        "--mount",
        f"type=volume,source={volumes['python']},target=/python,readonly",

        "--mount",
        f"type=volume,source={volumes['artifacts']},target=/artifacts",

        IMAGE,
    ]

    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=RUN_TIMEOUT,
        check=False,
        shell=False,
    )

    return {
        "status": (
            "success"
            if result.returncode == 0
            else "failed"
        ),
        "returncode": result.returncode,
        "stdout": result.stdout[-MAX_OUTPUT:],
        "stderr": result.stderr[-MAX_OUTPUT:],
    }


# --------------------------------------------------
# ARTIFACT EXPORT
# --------------------------------------------------

def export_deployment_artifacts(deployment_id, artifacts_volume):

    deployment_id = str(uuid.UUID(deployment_id))

    script = r"""
from pathlib import Path
import shutil
import sys

source = Path("/artifacts")
destination = Path("/storage/deployment_artifacts") / sys.argv[1]

required = [
    source / "build-results.json",
    source / "frontend-dist" / "index.html",
]

for item in required:
    if not item.is_file() or item.is_symlink():
        raise RuntimeError(f"Required artifact missing or invalid: {item.name}")

if destination.exists():
    shutil.rmtree(destination, ignore_errors=True)

destination.mkdir(parents=True, exist_ok=True)

try:
    total_size = 0
    file_count = 0

    for item in source.rglob("*"):
        if item.is_symlink():
            raise RuntimeError("Symbolic links are not allowed in artifacts")

        if item.is_file():
            total_size += item.stat().st_size
            file_count += 1

    if file_count > 100000 or total_size > 2048 * 1024 * 1024:
        raise RuntimeError("Artifact size or file count limit exceeded")

    shutil.copytree(source / "frontend-dist", destination / "frontend-dist")
    shutil.copy2(source / "build-results.json", destination / "build-results.json")
    if (source / "backend").is_dir():
        shutil.copytree(source / "backend", destination / "backend", symlinks=False)

    print("ARTIFACT_EXPORT_SUCCESS")
    print("FILES:", file_count)
    print("BYTES:", total_size)

except Exception:
    shutil.rmtree(destination, ignore_errors=True)
    raise
"""

    command = [
        "docker", "run",
        "--rm",
        "--pull=never",
        "--network", "none",
        "--read-only",
        "--user", "10001:10001",
        "--memory", "1g",
        "--cpus", "2",
        "--pids-limit", "128",
        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges",
        "--mount",
        f"type=volume,source={artifacts_volume},target=/artifacts,readonly",
        "--mount",
        f"type=volume,source={STORAGE_VOLUME},target=/storage",
        "--entrypoint", "python",
        IMAGE,
        "-c", script,
        deployment_id,
    ]

    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
        shell=False,
    )

    if result.returncode != 0:
        raise RuntimeError(
            "Artifact export failed: "
            f"{result.stderr[-3000:]}"
        )

    if "ARTIFACT_EXPORT_SUCCESS" not in result.stdout:
        raise RuntimeError("Artifact export was not confirmed")

    return result.stdout


# --------------------------------------------------
# PRODUCTION DOCKER IMAGE BUILDER
# --------------------------------------------------

def build_frontend_image(deployment_id):

    deployment_id = str(uuid.UUID(deployment_id))
    image_tag = f"deployflow-frontend:{deployment_id}"
    ctx_vol = f"deployflow-ctx-{deployment_id[:8]}"

    try:
        subprocess.run(["docker", "volume", "rm", "-f", ctx_vol], capture_output=True, check=False)
        subprocess.run(["docker", "volume", "create", ctx_vol], check=True, capture_output=True)

        copy_script = f"""
mkdir -p /ctx/frontend-dist /ctx/backend
if [ -d "/storage/deployment_artifacts/{deployment_id}/frontend-dist" ]; then
    cp -r /storage/deployment_artifacts/{deployment_id}/frontend-dist/. /ctx/frontend-dist/
fi
if [ -d "/storage/deployment_artifacts/{deployment_id}/backend" ]; then
    cp -r /storage/deployment_artifacts/{deployment_id}/backend/. /ctx/backend/
fi
"""
        copy_res = subprocess.run([
            "docker", "run", "--rm",
            "--user", "0:0",
            "--mount", f"type=volume,source={STORAGE_VOLUME},target=/storage,readonly",
            "--mount", f"type=volume,source={ctx_vol},target=/ctx",
            IMAGE,
            "sh", "-c", copy_script
        ], capture_output=True, text=True, timeout=120)

        if copy_res.returncode != 0:
            raise RuntimeError(f"Artifact retrieval failed: {copy_res.stderr[-2000:]}")

        helper_name = f"helper-{deployment_id[:8]}"
        subprocess.run(["docker", "rm", "-f", helper_name], capture_output=True)
        subprocess.run(["docker", "create", "--name", helper_name, "-v", f"{ctx_vol}:/ctx", "alpine", "true"], check=True, capture_output=True)
        subprocess.run(["docker", "cp", "image-builder/Dockerfile", f"{helper_name}:/ctx/Dockerfile"], check=True, capture_output=True)
        subprocess.run(["docker", "cp", "image-builder/nginx.conf", f"{helper_name}:/ctx/nginx.conf"], check=True, capture_output=True)
        subprocess.run(["docker", "cp", "image-builder/entrypoint.sh", f"{helper_name}:/ctx/entrypoint.sh"], check=True, capture_output=True)
        subprocess.run(["docker", "rm", "-f", helper_name], capture_output=True)

        tar_proc = subprocess.Popen([
            "docker", "run", "--rm",
            "-v", f"{ctx_vol}:/ctx",
            IMAGE,
            "tar", "-cf", "-", "-C", "/ctx", "."
        ], stdout=subprocess.PIPE)

        built = subprocess.run(
            [
                "docker", "build",
                "--pull=false",
                "--network=none",
                "--tag", image_tag,
                "-",
            ],
            stdin=tar_proc.stdout,
            capture_output=True,
            text=True,
            timeout=300,
            check=False,
            shell=False,
        )
        tar_proc.wait()

        if built.returncode != 0:
            raise RuntimeError("Docker image build failed: " + built.stderr[-3000:])

    finally:
        subprocess.run(["docker", "volume", "rm", "-f", ctx_vol], capture_output=True, check=False)

    inspected = subprocess.run(
        [
            "docker", "image", "inspect",
            image_tag,
            "--format", "{{.Id}} {{.Size}}",
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
        shell=False,
    )

    if inspected.returncode != 0:
        raise RuntimeError("Docker image verification failed")

    parts = inspected.stdout.strip().split()

    if len(parts) != 2:
        raise RuntimeError("Invalid Docker image metadata")

    return {
        "status": "success",
        "image_tag": image_tag,
        "image_id": parts[0],
        "size_bytes": int(parts[1]),
        "build_output": built.stdout[-3000:],
    }

# --------------------------------------------------

def scan_frontend_image(deployment_id, image_tag):
    """Scan the built image and persist its Trivy JSON report."""

    deployment_id = str(uuid.UUID(deployment_id))

    with safe_temporary_directory(
        prefix="deployflow-trivy-"
    ) as temp_dir:

        report_path = Path(temp_dir) / "trivy-report.json"

        scan = subprocess.run(
            [
                "trivy", "image",
                "--scanners", "vuln",
                "--skip-db-update",
                "--format", "json",
                "--output", str(report_path),
                image_tag,
            ],
            capture_output=True,
            text=True,
            timeout=600,
            check=False,
            shell=False,
        )

        if scan.returncode != 0 or not report_path.is_file():
            raise RuntimeError(
                "Trivy image scan failed: " + scan.stderr[-3000:]
            )

        try:
            report = json.loads(report_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            raise RuntimeError("Trivy generated an invalid JSON report") from None

        if not isinstance(report, dict) or not isinstance(report.get("Results"), list):
            raise RuntimeError("Trivy report structure is invalid")

        counts = {
            "CRITICAL": 0,
            "HIGH": 0,
            "MEDIUM": 0,
            "LOW": 0,
        }

        for result in report["Results"]:
            if not isinstance(result, dict):
                raise RuntimeError("Invalid Trivy result entry")

            vulnerabilities = result.get("Vulnerabilities") or []

            for vulnerability in vulnerabilities:
                if not isinstance(vulnerability, dict):
                    raise RuntimeError("Invalid vulnerability entry")

                severity = vulnerability.get("Severity")

                if severity in counts:
                    counts[severity] += 1

        copy_script = r"""
from pathlib import Path
import shutil
import sys

deployment_id = sys.argv[1]
source = Path("/report/trivy-report.json")
destination = Path("/storage/deployment_artifacts") / deployment_id / "trivy-report.json"

if not source.is_file() or source.is_symlink():
    raise RuntimeError("Trivy report is missing or invalid")

if not destination.parent.is_dir():
    destination.parent.mkdir(parents=True, exist_ok=True)

if destination.exists():
    destination.unlink()

shutil.copy2(source, destination)
print("TRIVY_REPORT_SAVED")
"""

        copy_command = [
            "docker", "run", "--rm",
            "--pull=never",
            "--network", "none",
            "--read-only",
            "--user", "10001:10001",
            "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges",
            "--mount",
            f"type=volume,source={STORAGE_VOLUME},target=/storage",
            "--mount",
            f"type=bind,source={temp_dir},target=/report,readonly",
            "--entrypoint", "python",
            IMAGE,
            "-c", copy_script,
            deployment_id,
        ]

        copied = subprocess.run(
            copy_command,
            capture_output=True,
            text=True,
            timeout=600,
            check=False,
            shell=False,
        )

        if copied.returncode != 0 or "TRIVY_REPORT_SAVED" not in copied.stdout:
            raise RuntimeError(
                "Trivy report storage failed: " + copied.stderr[-2000:]
            )

    return {
        "status": "success",
        "report_file": "trivy-report.json",
        "image_tag": image_tag,
        "counts": counts,
        "total": sum(counts.values()),
        "security_gate": (
            "passed"
            if counts["CRITICAL"] == 0 and counts["HIGH"] == 0
            else "failed"
        ),
    }

# COMPLETE DEPLOYMENT WORKFLOW
# --------------------------------------------------

def run_deployment(deployment_id):

    deployment_id = str(uuid.UUID(deployment_id))
    volumes = volume_names(deployment_id)

    # Verify all deployment-specific volumes.
    for name in volumes.values():
        inspect_volume(name)

    # Verify shared staging.
    inspect_staging_volume()

    # Initialize deployment volumes.
    initialize_source_volume(volumes["source"])
    initialize_artifacts_volume(volumes["artifacts"])
    initialize_dependency_volumes(
        volumes["npm"],
        volumes["python"],
    )

    prepare_deployment_source(
        deployment_id,
        volumes["source"],
    )

    dependency_output = install_deployment_dependencies(
        deployment_id,
        volumes,
    )

    result = run_build_container(volumes)

    if result.get("status") != "success":
        raise RuntimeError(
            f"Build failed; artifacts will not be exported. STDOUT: {result.get('stdout', '')[:2000]} STDERR: {result.get('stderr', '')[:2000]}"
        )

    artifact_output = export_deployment_artifacts(
        deployment_id,
        volumes["artifacts"],
    )

    # Build the deployment-specific frontend Docker image.
    image_result = build_frontend_image(deployment_id)

    if image_result.get("status") != "success":
        raise RuntimeError(
            "Frontend Docker image creation failed."
        )

    # Scan the newly built image before allowing deployment to continue.
    security_result = scan_frontend_image(
        deployment_id,
        image_result["image_tag"],
    )

    result["artifact_export"] = "success"
    result["artifact_output"] = artifact_output
    result["dependency_installation"] = "success"
    result["dependency_output"] = dependency_output

    result["deployment_id"] = deployment_id
    result["source_preparation"] = "success"
    result["docker_image"] = "success"
    result["docker_image_details"] = image_result
    result["security_scan"] = security_result

    return result


# --------------------------------------------------
# CONTAINER DEPLOYMENT
# --------------------------------------------------

def get_allocated_docker_ports():
    """Retrieve host ports currently bound by running Docker containers."""
    try:
        proc = subprocess.run(
            ["docker", "ps", "--format", "{{.Ports}}"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
            shell=False,
        )
        allocated = set()
        for line in proc.stdout.splitlines():
            for match in re.finditer(r":(\d+)->", line):
                allocated.add(int(match.group(1)))
        return allocated
    except Exception:
        return set()


def find_available_port(start=9100, end=9199):
    """Find an available host port in the given range, avoiding Docker and host conflicts."""
    allocated_docker = get_allocated_docker_ports()

    for port in range(start, end + 1):
        if port in allocated_docker:
            continue
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                    try:
                        s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                    except OSError:
                        pass
                s.bind(("0.0.0.0", port))
                return port
        except OSError:
            continue

    raise RuntimeError(f"No available ports in range {start}-{end}")


def deploy_application_container(deployment_id, image_tag, project_name, env_vars=None):
    """Deploy the built application container locally."""

    deployment_id = str(uuid.UUID(deployment_id))

    # Sanitize project_name for container naming
    safe_name = re.sub(
        r'[^a-z0-9-]', '-', project_name.lower().strip()
    )[:40]
    container_name = f"deployflow-app-{safe_name}-{deployment_id[:8]}"

    # Stop any previous containers for the same project to free resources & avoid conflicts
    try:
        old_containers = subprocess.run(
            ["docker", "ps", "-a", "--filter", f"name=deployflow-app-{safe_name}-", "--format", "{{.ID}}"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
            shell=False,
        )
        for cid in old_containers.stdout.split():
            subprocess.run(["docker", "rm", "-f", cid], capture_output=True, timeout=15, check=False)
    except Exception:
        pass

    # Find an available host port
    host_port = find_available_port(9100, 9199)

    # Stop any existing container with the exact same name
    subprocess.run(
        ["docker", "rm", "-f", container_name],
        capture_output=True,
        timeout=30,
        check=False,
        shell=False,
    )

    # Run the container
    env_vars = dict(env_vars or {})
    if "DATABASE_URL" not in env_vars:
        env_vars["DATABASE_URL"] = "postgresql://deployflow:deployflow@deployflow-postgres-1:5432/deployflow"
    if "REDIS_URL" not in env_vars:
        env_vars["REDIS_URL"] = "redis://deployflow-redis-1:6379/0"
    if "MONGO_URI" not in env_vars and "MONGODB_URI" not in env_vars:
        try:
            mongo_check = subprocess.run(["docker", "ps", "-q", "--filter", "name=deployflow-sidecar-mongo"], capture_output=True, text=True, timeout=10)
            if not mongo_check.stdout.strip():
                subprocess.run(["docker", "run", "-d", "--name", "deployflow-sidecar-mongo", "--network", "deployflow_default", "--restart", "unless-stopped", "mongo:6"], capture_output=True, timeout=60)
            env_vars["MONGO_URI"] = "mongodb://deployflow-sidecar-mongo:27017/app"
            env_vars["MONGODB_URI"] = "mongodb://deployflow-sidecar-mongo:27017/app"
        except Exception:
            pass

    command = [
        "docker", "run", "-d",
        "--name", container_name,
        "--restart", "unless-stopped",
        "--network", "deployflow_default",
        "-p", f"{host_port}:80",
        "--memory", "512m",
        "--cpus", "1.0",
        "--label", f"deployflow.deployment_id={deployment_id}",
        "--label", f"deployflow.project_name={project_name}",
        "--label", "deployflow.managed=true",
    ]

    # Inject configured environment variables
    for k, v in (env_vars or {}).items():
        if k and v is not None:
            command.extend(["-e", f"{k}={v}"])

    command.append(image_tag)

    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
        shell=False,
    )

    if result.returncode != 0:
        raise RuntimeError(
            f"Container start failed: {result.stderr[:2000]}"
        )

    container_id = result.stdout.strip()[:64]

    # Verify container is actually running
    inspect = subprocess.run(
        [
            "docker", "inspect",
            "--format", "{{.State.Running}}",
            container_id[:12],
        ],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
        shell=False,
    )

    if inspect.stdout.strip() != "true":
        raise RuntimeError("Container is not running after start")

    return {
        "status": "success",
        "container_id": container_id,
        "container_name": container_name,
        "host_port": host_port,
        "app_url": f"http://localhost:{host_port}",
    }


# --------------------------------------------------
# APPLICATION HEALTH VERIFICATION
# --------------------------------------------------

def verify_application_health(app_url, retries=15, delay=2):
    """
    Verify that a deployed application is responding and check its assets.
    Verifies root endpoint, CSS, JavaScript, and API endpoints.
    """
    app_url = app_url.rstrip("/")
    verified_assets = {"css": [], "js": [], "api": None}

    for attempt in range(retries):
        start = time.perf_counter()
        try:
            req = Request(app_url, method="GET", headers={"User-Agent": "DeployFlow-HealthCheck/1.0"})

            with urlopen(req, timeout=5) as resp:
                elapsed = round((time.perf_counter() - start) * 1000, 2)
                body = resp.read().decode("utf-8", errors="ignore")

                # If HTML was returned, verify CSS and JS asset paths
                if "<html" in body.lower() or "<!doctype" in body.lower():
                    # Check CSS links
                    for css_match in re.finditer(r'<link[^>]+href=["\']([^"\']+\.css[^"\']*)["\']', body, re.IGNORECASE):
                        css_href = css_match.group(1)
                        if not css_href.startswith(("http://", "https://", "//")):
                            asset_url = f"{app_url}/{css_href.lstrip('/')}"
                            try:
                                with urlopen(Request(asset_url, method="GET", headers={"User-Agent": "DeployFlow-HealthCheck/1.0"}), timeout=3) as a_resp:
                                    if a_resp.status < 400:
                                        verified_assets["css"].append({"path": css_href, "status": a_resp.status})
                            except Exception:
                                pass

                    # Check JS scripts
                    for js_match in re.finditer(r'<script[^>]+src=["\']([^"\']+\.js[^"\']*)["\']', body, re.IGNORECASE):
                        js_src = js_match.group(1)
                        if not js_src.startswith(("http://", "https://", "//")):
                            asset_url = f"{app_url}/{js_src.lstrip('/')}"
                            try:
                                with urlopen(Request(asset_url, method="GET", headers={"User-Agent": "DeployFlow-HealthCheck/1.0"}), timeout=3) as a_resp:
                                    if a_resp.status < 400:
                                        verified_assets["js"].append({"path": js_src, "status": a_resp.status})
                            except Exception:
                                pass

                # Check /health or /api if available
                for api_path in ["/api", "/health", "/docs"]:
                    try:
                        with urlopen(Request(f"{app_url}{api_path}", method="GET", headers={"User-Agent": "DeployFlow-HealthCheck/1.0"}), timeout=2) as api_resp:
                            if api_resp.status < 500:
                                verified_assets["api"] = {"endpoint": api_path, "status": api_resp.status}
                                break
                    except Exception:
                        pass

                if resp.status < 500:
                    return {
                        "status": "healthy",
                        "status_code": resp.status,
                        "response_ms": elapsed,
                        "retries_needed": attempt + 1,
                        "assets_verified": verified_assets,
                    }

        except HTTPError as http_err:
            elapsed = round((time.perf_counter() - start) * 1000, 2)
            if http_err.code < 500:
                return {
                    "status": "healthy",
                    "status_code": http_err.code,
                    "response_ms": elapsed,
                    "retries_needed": attempt + 1,
                    "assets_verified": verified_assets,
                }
        except (URLError, OSError):
            pass

        if attempt < retries - 1:
            time.sleep(delay)

    return {
        "status": "unhealthy",
        "error": (
            f"Application at {app_url} did not respond "
            f"after {retries} attempts"
        ),
        "retries_needed": retries,
    }


# --------------------------------------------------
# CONTAINER STATS
# --------------------------------------------------

def get_container_stats(deployment_id):
    """Get resource stats for a deployment's container."""

    deployment_id = str(uuid.UUID(deployment_id))

    # Find container by label
    find = subprocess.run(
        [
            "docker", "ps", "-q",
            "--filter",
            f"label=deployflow.deployment_id={deployment_id}",
        ],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
        shell=False,
    )

    container_id = find.stdout.strip()

    if not container_id:
        return {"status": "not_found"}

    # Get stats (use first container if multiple lines)
    container_id = container_id.splitlines()[0].strip()

    stats = subprocess.run(
        [
            "docker", "stats", "--no-stream",
            "--format",
            "{{.CPUPerc}}\t{{.MemUsage}}\t{{.NetIO}}\t{{.PIDs}}",
            container_id,
        ],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
        shell=False,
    )

    if stats.returncode != 0:
        return {
            "status": "error",
            "error": f"Failed to get stats: {stats.stderr[:500]}",
        }

    line = stats.stdout.strip()

    if not line:
        return {"status": "error", "error": "Empty stats output"}

    parts = line.split("\t")

    if len(parts) != 4:
        return {"status": "error", "error": "Unexpected stats format"}

    return {
        "status": "success",
        "container_id": container_id,
        "cpu_percent": parts[0],
        "mem_usage": parts[1],
        "net_io": parts[2],
        "pids": parts[3],
    }


# --------------------------------------------------
# RUNNING APPLICATIONS DISCOVERY & HTML PORTAL
# --------------------------------------------------

def get_running_applications():
    """Query Docker for all DeployFlow managed application containers."""
    try:
        proc = subprocess.run(
            [
                "docker", "ps",
                "--filter", "label=deployflow.managed=true",
                "--format", "{{.ID}}\t{{.Names}}\t{{.Ports}}\t{{.Status}}\t{{.Labels}}"
            ],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
            shell=False,
        )
        apps = []
        for line in proc.stdout.splitlines():
            line = line.strip()
            if not line:
                continue
            parts = line.split("\t")
            cid = parts[0] if len(parts) > 0 else ""
            cname = parts[1] if len(parts) > 1 else ""
            cports = parts[2] if len(parts) > 2 else ""
            cstatus = parts[3] if len(parts) > 3 else ""
            labels = parts[4] if len(parts) > 4 else ""

            proj_name = ""
            dep_id = ""
            for item in labels.split(","):
                if item.startswith("deployflow.project_name="):
                    proj_name = item.split("=", 1)[1]
                elif item.startswith("deployflow.deployment_id="):
                    dep_id = item.split("=", 1)[1]

            port_match = re.search(r":(\d+)->80/tcp", cports) or re.search(r":(\d+)->", cports)
            host_port = port_match.group(1) if port_match else None

            if not proj_name and cname.startswith("deployflow-app-"):
                proj_name = cname[len("deployflow-app-"):].rsplit("-", 1)[0]

            apps.append({
                "container_id": cid[:12],
                "container_name": cname,
                "project_name": proj_name or "Application",
                "port": host_port,
                "status": cstatus,
                "deployment_id": dep_id,
                "url": f"http://localhost:{host_port}" if host_port else None
            })
        return apps
    except Exception:
        return []


def render_applications_html(apps):
    """Render a modern dark-mode application portal for port 8765."""
    app_cards = ""
    for app in apps:
        port = app["port"] or "Unknown"
        name = app["project_name"].capitalize()
        status = app["status"]
        is_healthy = "healthy" in status or "Up" in status
        badge_color = "emerald" if is_healthy else "amber"
        direct_url = app["url"] or f"http://localhost:{port}"
        gateway_url = f"/proxy/{port}/" if port != "Unknown" else "#"

        app_cards += f"""
        <div class="card">
            <div class="card-header">
                <div class="app-avatar">{name[:2].upper()}</div>
                <div>
                    <h3 class="app-title">{name}</h3>
                    <div class="port-badge">PORT {port}</div>
                </div>
            </div>
            <div class="status-badge {badge_color}">
                <span class="status-dot"></span>
                <span>{status}</span>
            </div>
            <div class="card-meta">
                <span>Container: <code>{app['container_name']}</code></span>
            </div>
            <div class="card-actions">
                <a href="{direct_url}" target="_blank" class="btn btn-primary">
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"></path><polyline points="15 3 21 3 21 9"></polyline><line x1="10" y1="14" x2="21" y2="3"></line></svg>
                    Open on Port {port}
                </a>
                <a href="{gateway_url}" target="_blank" class="btn btn-secondary">
                    Run in Gateway (8765)
                </a>
            </div>
        </div>
        """

    if not app_cards:
        app_cards = """
        <div class="empty-state">
            <p>No active applications detected yet.</p>
            <p class="text-subtle">Deploy an application in DeployFlow Studio to see it running here.</p>
        </div>
        """

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>DeployFlow - Running Applications (Port 8765)</title>
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
    <style>
        * {{ margin: 0; padding: 0; box-sizing: border-box; }}
        body {{
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
            background-color: #0b0f19;
            color: #f1f5f9;
            min-height: 100vh;
            display: flex;
            flex-direction: column;
        }}
        header {{
            background: #0f172a;
            border-bottom: 1px solid #1e293b;
            padding: 1rem 2rem;
            display: flex;
            justify-content: space-between;
            align-items: center;
        }}
        .brand {{
            display: flex;
            align-items: center;
            gap: 0.75rem;
        }}
        .brand-icon {{
            width: 34px;
            height: 34px;
            background: linear-gradient(135deg, #6366f1, #3b82f6);
            border-radius: 8px;
            display: flex;
            align-items: center;
            justify-content: center;
            font-weight: 700;
            color: #fff;
            box-shadow: 0 4px 12px rgba(99, 102, 241, 0.35);
        }}
        .brand-title {{
            font-size: 1.15rem;
            font-weight: 700;
            letter-spacing: -0.02em;
        }}
        .badge-port {{
            background: #1e1b4b;
            color: #818cf8;
            border: 1px solid #3730a3;
            padding: 0.2rem 0.6rem;
            border-radius: 9999px;
            font-size: 0.75rem;
            font-weight: 600;
        }}
        .header-actions {{
            display: flex;
            gap: 0.75rem;
            align-items: center;
        }}
        .container {{
            max-width: 1200px;
            margin: 0 auto;
            padding: 2.5rem 1.5rem;
            flex: 1;
            width: 100%;
        }}
        .hero {{
            margin-bottom: 2.5rem;
        }}
        .hero h1 {{
            font-size: 2rem;
            font-weight: 700;
            letter-spacing: -0.03em;
            margin-bottom: 0.5rem;
        }}
        .hero p {{
            color: #94a3b8;
            font-size: 0.95rem;
        }}
        .grid {{
            display: grid;
            grid-template-columns: repeat(auto-fill, minmax(340px, 1fr));
            gap: 1.5rem;
        }}
        .card {{
            background: #131d31;
            border: 1px solid #1e293b;
            border-radius: 14px;
            padding: 1.25rem;
            display: flex;
            flex-direction: column;
            gap: 1rem;
            transition: transform 0.15s ease, border-color 0.15s ease, box-shadow 0.15s ease;
        }}
        .card:hover {{
            transform: translateY(-2px);
            border-color: #38bdf8;
            box-shadow: 0 8px 24px rgba(56, 189, 248, 0.12);
        }}
        .card-header {{
            display: flex;
            align-items: center;
            gap: 0.85rem;
        }}
        .app-avatar {{
            width: 44px;
            height: 44px;
            background: #1e293b;
            border: 1px solid #334155;
            border-radius: 10px;
            display: flex;
            align-items: center;
            justify-content: center;
            font-weight: 700;
            color: #38bdf8;
            font-size: 1.1rem;
        }}
        .app-title {{
            font-size: 1.1rem;
            font-weight: 600;
        }}
        .port-badge {{
            color: #38bdf8;
            font-family: monospace;
            font-size: 0.8rem;
            margin-top: 0.15rem;
        }}
        .status-badge {{
            display: inline-flex;
            align-items: center;
            gap: 0.45rem;
            font-size: 0.75rem;
            padding: 0.35rem 0.75rem;
            border-radius: 9999px;
            width: fit-content;
        }}
        .status-badge.emerald {{
            background: rgba(16, 185, 129, 0.15);
            color: #34d399;
            border: 1px solid rgba(16, 185, 129, 0.3);
        }}
        .status-badge.amber {{
            background: rgba(245, 158, 11, 0.15);
            color: #fbbf24;
            border: 1px solid rgba(245, 158, 11, 0.3);
        }}
        .status-dot {{
            width: 7px;
            height: 7px;
            border-radius: 50%;
            background: currentColor;
            display: inline-block;
        }}
        .card-meta {{
            font-size: 0.75rem;
            color: #64748b;
        }}
        .card-meta code {{
            background: #0f172a;
            padding: 0.15rem 0.4rem;
            border-radius: 4px;
            color: #cbd5e1;
            font-family: monospace;
        }}
        .card-actions {{
            display: flex;
            gap: 0.6rem;
            margin-top: auto;
            padding-top: 0.75rem;
            border-top: 1px solid #1e293b;
        }}
        .btn {{
            display: inline-flex;
            align-items: center;
            justify-content: center;
            gap: 0.45rem;
            font-size: 0.82rem;
            font-weight: 600;
            padding: 0.55rem 0.95rem;
            border-radius: 8px;
            text-decoration: none;
            cursor: pointer;
            transition: all 0.15s ease;
            flex: 1;
        }}
        .btn-primary {{
            background: #2563eb;
            color: #ffffff;
            border: 1px solid #3b82f6;
        }}
        .btn-primary:hover {{
            background: #1d4ed8;
        }}
        .btn-secondary {{
            background: #1e293b;
            color: #cbd5e1;
            border: 1px solid #334155;
        }}
        .btn-secondary:hover {{
            background: #334155;
            color: #ffffff;
        }}
        .btn-studio {{
            background: #4f46e5;
            color: #ffffff;
            border: 1px solid #6366f1;
            padding: 0.45rem 0.95rem;
            border-radius: 8px;
            text-decoration: none;
            font-size: 0.82rem;
            font-weight: 600;
        }}
        .btn-studio:hover {{
            background: #4338ca;
        }}
        .empty-state {{
            grid-column: 1 / -1;
            text-align: center;
            padding: 4rem 1rem;
            background: #131d31;
            border: 1px dashed #334155;
            border-radius: 14px;
            color: #94a3b8;
        }}
        .text-subtle {{
            font-size: 0.85rem;
            color: #64748b;
            margin-top: 0.4rem;
        }}
        footer {{
            border-top: 1px solid #1e293b;
            padding: 1.25rem 2rem;
            text-align: center;
            font-size: 0.8rem;
            color: #64748b;
            background: #0f172a;
        }}
    </style>
</head>
<body>
    <header>
        <div class="brand">
            <div class="brand-icon">DF</div>
            <div class="brand-title">DeployFlow Application Gateway</div>
            <span class="badge-port">PORT 8765</span>
        </div>
        <div class="header-actions">
            <a href="http://localhost:5174" target="_blank" class="btn-studio">
                Open DeployFlow Studio (5174) &rarr;
            </a>
        </div>
    </header>

    <main class="container">
        <div class="hero">
            <h1>Active Applications ({len(apps)})</h1>
            <p>Direct port access and gateway routing for all deployed application containers.</p>
        </div>

        <div class="grid">
            {app_cards}
        </div>
    </main>

    <footer>
        DeployFlow Automated Cloud-Native Application Deployment Platform &bull; Runner Agent Gateway on Port 8765
    </footer>
</body>
</html>"""
    return html


# --------------------------------------------------
# HTTP API HANDLER
# --------------------------------------------------

class AgentHandler(BaseHTTPRequestHandler):

    server_version = "DeployFlowRunner/1.0"
    sys_version = ""

    def respond(self, status, payload):

        body = json.dumps(payload).encode("utf-8")

        self.send_response(status)

        self.send_header(
            "Content-Type",
            "application/json"
        )

        self.send_header(
            "Content-Length",
            str(len(body))
        )

        self.send_header(
            "Cache-Control",
            "no-store"
        )

        self.end_headers()
        self.wfile.write(body)

    def respond_html(self, status, html_content):
        body = html_content.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
        self.end_headers()
        self.wfile.write(body)

    def redirect(self, location):
        self.send_response(302)
        self.send_header("Location", location)
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()

    def handle_proxy(self, port, subpath):
        target_url = f"http://127.0.0.1:{port}/{subpath.lstrip('/')}"
        try:
            headers = {}
            for k, v in self.headers.items():
                if k.lower() not in ("host", "accept-encoding"):
                    headers[k] = v
            headers["Host"] = f"localhost:{port}"

            req = Request(target_url, headers=headers)
            with urlopen(req, timeout=15) as resp:
                self.send_response(resp.status)
                for header, value in resp.headers.items():
                    if header.lower() not in ("transfer-encoding", "content-encoding", "connection"):
                        self.send_header(header, value)
                self.end_headers()
                self.wfile.write(resp.read())
        except HTTPError as e:
            self.send_response(e.code)
            for header, value in e.headers.items():
                if header.lower() not in ("transfer-encoding", "content-encoding", "connection"):
                    self.send_header(header, value)
            self.end_headers()
            self.wfile.write(e.read())
        except Exception as exc:
            self.respond(502, {"error": f"Failed to proxy to port {port}: {str(exc)}"})

    # --------------------------------------------------

    def client_allowed(self):

        client_ip = self.client_address[0]

        print(
            f"[Runner Agent] Incoming client IP: {client_ip}",
            flush=True
        )

        try:
            address = ipaddress.ip_address(client_ip)

            return (
                address.is_loopback
                or address.is_private
            )

        except ValueError:
            return False

    # --------------------------------------------------

    def do_GET(self):

        if not self.client_allowed():
            self.respond(403, {"error": "Forbidden"})
            return

        clean_path = self.path.split("?")[0].rstrip("/")

        if self.path == "/health":

            self.respond(
                200,
                {"status": "healthy"}
            )

        elif self.path.startswith("/container-stats"):
            # Parse query string
            from urllib.parse import urlparse, parse_qs
            parsed = urlparse(self.path)
            params = parse_qs(parsed.query)

            if not TOKEN:
                self.respond(503, {"error": "Agent token is not configured"})
                return

            authorization = self.headers.get("Authorization", "")
            expected = f"Bearer {TOKEN}"
            if not hmac.compare_digest(authorization, expected):
                self.respond(401, {"error": "Unauthorized"})
                return

            deployment_id = params.get("deployment_id", [None])[0]
            if not deployment_id:
                self.respond(400, {"error": "deployment_id parameter required"})
                return

            try:
                deployment_id = str(uuid.UUID(deployment_id))
            except (ValueError, TypeError):
                self.respond(400, {"error": "Invalid deployment_id"})
                return

            try:
                result = get_container_stats(deployment_id)
                self.respond(200, result)
            except Exception as exc:
                print(
                    f"[Runner Agent] Stats failed: {type(exc).__name__}: {exc}",
                    flush=True
                )
                self.respond(500, {"error": str(exc)[:500]})

        elif clean_path in ("", "/", "/apps", "/applications"):
            accept = self.headers.get("Accept", "")
            apps = get_running_applications()
            if "application/json" in accept and "text/html" not in accept:
                self.respond(200, {"status": "healthy", "count": len(apps), "applications": apps})
            else:
                self.respond_html(200, render_applications_html(apps))

        elif clean_path in ("/api/applications", "/api/apps"):
            apps = get_running_applications()
            self.respond(200, {"status": "healthy", "count": len(apps), "applications": apps})

        elif clean_path.startswith("/proxy/"):
            sub = self.path[len("/proxy/"):]
            parts = sub.split("/", 1)
            target_port = parts[0]
            subpath = parts[1] if len(parts) > 1 else ""
            if target_port.isdigit():
                self.handle_proxy(target_port, "/" + subpath)
            else:
                self.respond(400, {"error": "Invalid proxy target port"})

        elif clean_path.lstrip("/").isdigit():
            target_port = clean_path.lstrip("/")
            self.redirect(f"http://localhost:{target_port}/")

        elif clean_path.startswith("/app/"):
            target = clean_path[len("/app/"):].strip("/")
            if target.isdigit():
                self.redirect(f"http://localhost:{target}/")
            else:
                apps = get_running_applications()
                matched = next((a for a in apps if a["project_name"].lower() == target.lower()), None)
                if matched and matched.get("port"):
                    self.redirect(f"http://localhost:{matched['port']}/")
                else:
                    self.respond(404, {"error": f"Application '{target}' not found"})

        else:
            self.respond(
                404,
                {"error": "Not found"}
            )

    # --------------------------------------------------

    def _authenticate(self):
        """Check bearer token. Returns True if OK, sends error response if not."""
        if not TOKEN:
            self.respond(503, {"error": "Agent token is not configured"})
            return False

        authorization = self.headers.get("Authorization", "")
        expected = f"Bearer {TOKEN}"
        if not hmac.compare_digest(authorization, expected):
            self.respond(401, {"error": "Unauthorized"})
            return False

        return True

    def _read_body(self, max_size=None):
        """Read and parse JSON body. Returns parsed dict or None (error already sent)."""
        limit = max_size or MAX_BODY
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > limit:
                self.respond(413, {"error": "Invalid request size"})
                return None

            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict):
                raise ValueError("Invalid request")
            return payload

        except (ValueError, TypeError, KeyError, json.JSONDecodeError):
            self.respond(400, {"error": "Invalid request body"})
            return None

    def do_POST(self):

        if not self.client_allowed():
            self.respond(403, {"error": "Forbidden"})
            return

        # ----- /run endpoint (existing build pipeline) -----
        if self.path == "/run":
            if not self._authenticate():
                return

            payload = self._read_body()
            if payload is None:
                return

            try:
                if set(payload.keys()) != {"deployment_id"}:
                    raise ValueError("Invalid request fields")
                deployment_id = str(uuid.UUID(payload["deployment_id"]))
            except (ValueError, TypeError, KeyError):
                self.respond(400, {"error": "Invalid deployment request"})
                return

            if not run_lock.acquire(timeout=1800):
                self.respond(409, {"error": "Timed out waiting for another build to finish"})
                return

            try:
                print(
                    f"[Runner Agent] Starting deployment {deployment_id}",
                    flush=True
                )
                result = run_deployment(deployment_id)
                self.respond(200, result)

            except subprocess.TimeoutExpired:
                self.respond(504, {"error": "Build execution timed out"})

            except Exception as exc:
                print(
                    f"[Runner Agent] Deployment failed: {type(exc).__name__}: {exc}",
                    flush=True
                )
                traceback.print_exc()
                self.respond(500, {"error": str(exc)})

            finally:
                run_lock.release()

        # ----- /deploy endpoint (container deployment) -----
        elif self.path == "/deploy":
            if not self._authenticate():
                return

            payload = self._read_body(max_size=4096)
            if payload is None:
                return

            try:
                deployment_id = str(uuid.UUID(payload["deployment_id"]))
                image_tag = str(payload["image_tag"])
                project_name = str(payload["project_name"])
                env_vars = payload.get("env_vars", {})

                if not image_tag.startswith("deployflow-frontend:"):
                    raise ValueError("Invalid image tag")

            except (ValueError, TypeError, KeyError):
                self.respond(400, {"error": "Invalid deploy request"})
                return

            try:
                print(
                    f"[Runner Agent] Deploying container for {deployment_id}",
                    flush=True
                )
                result = deploy_application_container(
                    deployment_id, image_tag, project_name, env_vars=env_vars
                )
                self.respond(200, result)

            except Exception as exc:
                print(
                    f"[Runner Agent] Container deploy failed: {type(exc).__name__}: {exc}",
                    flush=True
                )
                traceback.print_exc()
                self.respond(500, {"error": str(exc)[:1000]})

        # ----- /health-check endpoint (app health verification) -----
        elif self.path == "/health-check":
            if not self._authenticate():
                return

            payload = self._read_body(max_size=4096)
            if payload is None:
                return

            app_url = payload.get("app_url")
            retries = payload.get("retries", 10)
            delay = payload.get("delay", 3)

            if not isinstance(app_url, str) or not app_url.startswith("http"):
                self.respond(400, {"error": "Invalid app_url"})
                return

            if not isinstance(retries, int) or not 1 <= retries <= 30:
                retries = 10
            if not isinstance(delay, (int, float)) or not 0.5 <= delay <= 10:
                delay = 3

            try:
                print(
                    f"[Runner Agent] Health check for {app_url}",
                    flush=True
                )
                result = verify_application_health(app_url, retries, delay)
                self.respond(200, result)

            except Exception as exc:
                print(
                    f"[Runner Agent] Health check failed: {type(exc).__name__}: {exc}",
                    flush=True
                )
                self.respond(500, {"error": str(exc)[:500]})

        else:
            self.respond(404, {"error": "Not found"})

    # --------------------------------------------------

    def log_message(self, format, *args):

        print(
            f"[Runner Agent] Client={self.client_address[0]} "
            f"{format % args}"
        )


# --------------------------------------------------
# START SERVER
# --------------------------------------------------

if __name__ == "__main__":

    if not TOKEN:
        raise SystemExit(
            "DEPLOYFLOW_RUNNER_TOKEN is missing"
        )

    print(
        f"DeployFlow Runner Agent listening on port {PORT}",
        flush=True
    )

    server = ThreadingHTTPServer(
        (HOST, PORT),
        AgentHandler
    )

    server.serve_forever()
