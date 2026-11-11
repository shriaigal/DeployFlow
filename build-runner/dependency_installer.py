
import json
import os
import re
import shutil
import subprocess
import sys
import uuid
from pathlib import Path
from urllib.parse import urlparse


ALLOWED_NPM_HOST = "registry.npmjs.org"
MAX_REQUIREMENTS_BYTES = 512 * 1024


def run(command, cwd, env):
    result = subprocess.run(
        command,
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
        shell=False,
    )

    if result.returncode != 0:
        raise RuntimeError(
            f"Dependency command failed: {command[0]}\n"
            f"{result.stderr[-12000:]}"
        )

    return result.stdout[-12000:]


def validate_npm(frontend):
    package_file = frontend / "package.json"
    lock_file = frontend / "package-lock.json"

    if not package_file.is_file() or not lock_file.is_file():
        raise RuntimeError("Frontend package manifests are missing")

    package = json.loads(package_file.read_text())
    lock = json.loads(lock_file.read_text())

    if lock.get("lockfileVersion") not in (2, 3):
        raise RuntimeError("Unsupported npm lockfile version")

    if not isinstance(package.get("dependencies", {}), dict):
        raise RuntimeError("Invalid npm dependencies")

    if not isinstance(package.get("devDependencies", {}), dict):
        raise RuntimeError("Invalid npm devDependencies")

    packages = lock.get("packages", {})

    if not isinstance(packages, dict):
        raise RuntimeError("Invalid npm lockfile packages")

    for item in packages.values():
        if not isinstance(item, dict):
            raise RuntimeError("Invalid npm lockfile entry")

        if item.get("link"):
            raise RuntimeError("Linked npm packages are not supported")

        resolved = item.get("resolved")

        if not resolved:
            continue

        parsed = urlparse(resolved)

        if (
            parsed.scheme != "https"
            or parsed.hostname != ALLOWED_NPM_HOST
            or parsed.port not in (None, 443)
            or parsed.username is not None
            or parsed.password is not None
            or parsed.query
            or parsed.fragment
        ):
            raise RuntimeError("Unapproved npm package download source")


def validate_python(requirements):
    if not requirements.is_file():
        raise RuntimeError("Python requirements.txt is missing")

    if requirements.stat().st_size > MAX_REQUIREMENTS_BYTES:
        raise RuntimeError("Python requirements file is too large")

    for raw in requirements.read_text().splitlines():
        line = raw.strip()

        if not line or line.startswith("#"):
            continue

        if line.startswith("-") or "://" in line or "\\" in line:
            raise RuntimeError("Unsupported Python requirement syntax")

        if re.search(r"\s+#", line):
            line = line.split(" #", 1)[0].strip()

        if not re.fullmatch(
            r"[A-Za-z0-9_.-]+(?:\[[A-Za-z0-9_,.-]+\])?"
            r"\s*(?:[<>=!~]=?\s*[A-Za-z0-9.*+_-]+"
            r"(?:\s*,\s*[<>=!~]=?\s*[A-Za-z0-9.*+_-]+)*)?"
            r"(?:\s*;\s*[A-Za-z0-9_. '\"]+)?",
            line,
        ):
            raise RuntimeError("Invalid or unsupported Python requirement")


def main():
    if len(sys.argv) != 2:
        raise RuntimeError("A deployment UUID is required")

    deployment_id = str(uuid.UUID(sys.argv[1]))

    staging = Path("/staging").resolve()
    deployment = (staging / deployment_id).resolve()

    if not deployment.is_dir() or not deployment.is_relative_to(staging):
        raise RuntimeError("Invalid deployment staging directory")

    entries = list(deployment.iterdir())
    source = entries[0] if len(entries) == 1 and entries[0].is_dir() else deployment

    for item in source.rglob("*"):
        if item.is_symlink():
            raise RuntimeError("Symbolic links are not allowed")

    frontend = source / "frontend"
    backend = source / "backend"

    validate_npm(frontend)
    validate_python(backend / "requirements.txt")

    npm_root = Path("/npm/project")
    python_root = Path("/python/site-packages")

    npm_root.mkdir(parents=True, exist_ok=True)
    python_root.mkdir(parents=True, exist_ok=True)

    if any(npm_root.iterdir()) or any(python_root.iterdir()):
        raise RuntimeError("Dependency volumes must be empty")

    shutil.copy2(frontend / "package.json", npm_root / "package.json")
    shutil.copy2(frontend / "package-lock.json", npm_root / "package-lock.json")

    env = os.environ.copy()
    env["HTTP_PROXY"] = "http://dependency-proxy:3128"
    env["HTTPS_PROXY"] = "http://dependency-proxy:3128"
    env["http_proxy"] = "http://dependency-proxy:3128"
    env["https_proxy"] = "http://dependency-proxy:3128"
    env["npm_config_ignore_scripts"] = "true"
    env["npm_config_audit"] = "false"
    env["npm_config_fund"] = "false"
    env["npm_config_cache"] = "/tmp/npm-cache"
    env["TMPDIR"] = "/tmp"
    env["npm_config_registry"] = "https://registry.npmjs.org/"

    print("Installing npm dependencies...")
    run(
        [
            "npm", "ci",
            "--ignore-scripts",
            "--no-audit",
            "--no-fund",
            "--registry=https://registry.npmjs.org/",
        ],
        npm_root,
        env,
    )

    print("Installing Python dependencies...")
    run(
        [
            "python", "-m", "pip", "install",
            "--disable-pip-version-check",
            "--only-binary=:all:",
            "--no-compile",
            "--no-cache-dir",
            "--index-url=https://pypi.org/simple/",
            "--target=/python/site-packages",
            "-r", str(backend / "requirements.txt"),
        ],
        source,
        env,
    )

    print("DEPENDENCY_INSTALLATION_SUCCESS")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"DEPENDENCY_INSTALLATION_FAILED: {exc}", file=sys.stderr)
        sys.exit(1)
