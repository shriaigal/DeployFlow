import hmac
import ipaddress
import json
import os
import re
import subprocess
import traceback
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import shutil
import tempfile
from pathlib import Path


# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

HOST = "0.0.0.0"
PORT = 8765

IMAGE = "deployflow-build-runner:latest"
STAGING_VOLUME = "deployflow_build_staging"
STORAGE_VOLUME = "deployflow_storage"

TOKEN = os.environ.get("DEPLOYFLOW_RUNNER_TOKEN", "")

MAX_BODY = 1024
MAX_OUTPUT = 100_000

PREPARE_TIMEOUT = 60
RUN_TIMEOUT = 600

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

        "--memory", "1g",
        "--cpus", "1",
        "--pids-limit", "64",

        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges",

        "--tmpfs", "/tmp:size=256m,noexec,nosuid",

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
        timeout=600,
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
        "--memory", "512m",
        "--cpus", "1",
        "--pids-limit", "64",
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

        "--memory", "512m",
        "--cpus", "1",
        "--pids-limit", "64",

        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges",

        "--tmpfs", "/tmp:size=128m,noexec,nosuid",
        "--tmpfs",
        "/workspace:size=1g,uid=10001,gid=10001,mode=0700,exec",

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
    raise RuntimeError("Artifact destination already exists")

destination.mkdir(parents=True, exist_ok=False)

try:
    total_size = 0
    file_count = 0

    for item in source.rglob("*"):
        if item.is_symlink():
            raise RuntimeError("Symbolic links are not allowed in artifacts")

        if item.is_file():
            total_size += item.stat().st_size
            file_count += 1

    if file_count > 10000 or total_size > 500 * 1024 * 1024:
        raise RuntimeError("Artifact size or file count limit exceeded")

    shutil.copytree(source / "frontend-dist", destination / "frontend-dist")
    shutil.copy2(source / "build-results.json", destination / "build-results.json")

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
        "--memory", "512m",
        "--cpus", "1",
        "--pids-limit", "64",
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
        timeout=120,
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

    with tempfile.TemporaryDirectory(
        prefix="deployflow-image-"
    ) as temp_dir:

        context = Path(temp_dir)

        # Copy verified artifacts from the Docker storage volume.
        copy_script = r"""
from pathlib import Path
import shutil

source = Path("/storage/deployment_artifacts") / __import__("sys").argv[1]
destination = Path("/output")

frontend = source / "frontend-dist"

if not (frontend / "index.html").is_file():
    raise RuntimeError("Frontend index.html missing")

if source.is_symlink() or frontend.is_symlink():
    raise RuntimeError("Symlinks are not allowed")

for item in frontend.rglob("*"):
    if item.is_symlink():
        raise RuntimeError("Symlink detected in frontend artifacts")

shutil.copytree(frontend, destination / "frontend-dist")
print("ARTIFACT_COPY_SUCCESS")
"""

        copy_command = [
            "docker", "run", "--rm",
            "--network", "none",
            "--read-only",
            "--user", "10001:10001",
            "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges",
            "--mount",
            f"type=volume,source={STORAGE_VOLUME},target=/storage,readonly",
            "--mount",
            f"type=bind,source={context},target=/output",
            "--entrypoint", "python",
            IMAGE,
            "-c", copy_script,
            deployment_id,
        ]

        copied = subprocess.run(
            copy_command,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
            shell=False,
        )

        if copied.returncode != 0:
            raise RuntimeError(
                "Artifact retrieval failed: " + copied.stderr[-2000:]
            )

        shutil.copy2(
            Path("frontend") / "nginx.conf",
            context / "nginx.conf",
        )

        shutil.copy2(
            Path("image-builder") / "Dockerfile",
            context / "Dockerfile",
        )

        built = subprocess.run(
            [
                "docker", "build",
                "--pull=false",
                "--network=none",
                "--tag", image_tag,
                str(context),
            ],
            capture_output=True,
            text=True,
            timeout=300,
            check=False,
            shell=False,
        )

        if built.returncode != 0:
            raise RuntimeError(
                "Docker image build failed: " + built.stderr[-3000:]
            )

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

    with tempfile.TemporaryDirectory(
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

if not destination.parent.is_dir() or destination.exists():
    raise RuntimeError("Deployment artifact destination is invalid")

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
            timeout=120,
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
            "Build failed; artifacts will not be exported."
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

    # --------------------------------------------------

    def client_allowed(self):

        client_ip = self.client_address[0]

        print(
            f"[Runner Agent] Incoming client IP: {client_ip}",
            flush=True
        )

        try:
            address = ipaddress.ip_address(client_ip)
            return address.is_loopback

        except ValueError:
            return False

    # --------------------------------------------------

    def do_GET(self):

        if not self.client_allowed():
            self.respond(403, {"error": "Forbidden"})
            return

        if self.path == "/health":

            self.respond(
                200,
                {"status": "healthy"}
            )

        else:
            self.respond(
                404,
                {"error": "Not found"}
            )

    # --------------------------------------------------

    def do_POST(self):

        if not self.client_allowed():
            self.respond(403, {"error": "Forbidden"})
            return

        if self.path != "/run":
            self.respond(404, {"error": "Not found"})
            return

        if not TOKEN:
            self.respond(
                503,
                {"error": "Agent token is not configured"}
            )
            return

        authorization = self.headers.get(
            "Authorization",
            ""
        )

        expected = f"Bearer {TOKEN}"

        if not hmac.compare_digest(
            authorization,
            expected
        ):
            self.respond(
                401,
                {"error": "Unauthorized"}
            )
            return

        # Validate request body.
        try:

            length = int(
                self.headers.get("Content-Length", "0")
            )

            if length <= 0 or length > MAX_BODY:
                self.respond(
                    413,
                    {"error": "Invalid request size"}
                )
                return

            payload = json.loads(
                self.rfile.read(length)
            )

            if not isinstance(payload, dict):
                raise ValueError("Invalid request")

            if set(payload.keys()) != {"deployment_id"}:
                raise ValueError("Invalid request fields")

            deployment_id = str(
                uuid.UUID(payload["deployment_id"])
            )

        except (
            ValueError,
            TypeError,
            KeyError,
            json.JSONDecodeError,
        ):
            self.respond(
                400,
                {"error": "Invalid deployment request"}
            )
            return

        # Prevent concurrent builds.
        if not run_lock.acquire(blocking=False):

            self.respond(
                409,
                {"error": "Another build is running"}
            )
            return

        try:

            print(
                f"[Runner Agent] Starting deployment {deployment_id}",
                flush=True
            )

            result = run_deployment(deployment_id)

            self.respond(200, result)

        except subprocess.TimeoutExpired:

            self.respond(
                504,
                {"error": "Build execution timed out"}
            )

        except Exception as exc:

            print(
                f"[Runner Agent] Deployment failed: {type(exc).__name__}: {exc}",
                flush=True
            )
            traceback.print_exc()

            self.respond(
                500,
                {"error": "Runner execution failed"}
            )

        finally:
            run_lock.release()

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
