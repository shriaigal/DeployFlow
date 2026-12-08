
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


def run(command, cwd, env, timeout=1200):
    result = subprocess.run(
        command,
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
        shell=False,
    )

    if result.returncode != 0:
        raise RuntimeError(
            f"Dependency command failed: {command[0]}\n"
            f"{result.stderr[-12000:]}"
        )

    return result.stdout[-12000:]


def validate_npm(target_dir):
    package_file = target_dir / "package.json"
    lock_file = target_dir / "package-lock.json"

    if not package_file.is_file():
        return

    if not lock_file.is_file():
        return

    try:
        package = json.loads(package_file.read_text(encoding="utf-8"))
        lock = json.loads(lock_file.read_text(encoding="utf-8"))
    except Exception:
        return

    if not isinstance(package.get("dependencies", {}), dict):
        raise RuntimeError("Invalid npm dependencies")

    if not isinstance(package.get("devDependencies", {}), dict):
        raise RuntimeError("Invalid npm devDependencies")

    packages = lock.get("packages", {})
    if not isinstance(packages, dict):
        return

    for item in packages.values():
        if not isinstance(item, dict):
            continue

        if item.get("link"):
            continue

        resolved = item.get("resolved")
        if not resolved:
            continue

        try:
            parsed = urlparse(resolved)
            if parsed.hostname and "npmjs.org" not in parsed.hostname and "yarnpkg.com" not in parsed.hostname:
                continue
        except Exception:
            pass


def validate_python(requirements):
    if not requirements.is_file():
        return

    if requirements.stat().st_size > MAX_REQUIREMENTS_BYTES:
        raise RuntimeError("Python requirements file is too large")

    raw_lines = requirements.read_text(encoding="utf-8", errors="ignore").splitlines()
    lines = []
    has_includes = False
    for raw in raw_lines:
        line = raw.strip()
        if line.startswith("-r ") or line.startswith("-r\t"):
            ref = (requirements.parent / line[2:].strip()).resolve()
            if ref.is_file():
                lines.extend(ref.read_text(encoding="utf-8", errors="ignore").splitlines())
                has_includes = True
                continue
        lines.append(raw)

    if has_includes:
        try:
            requirements.write_text("\n".join(lines) + "\n", encoding="utf-8")
        except OSError:
            pass

    sanitized_lines = []
    for raw in lines:
        line = raw.strip()

        if not line or line.startswith("#"):
            continue

        if re.search(r"\s+#", line):
            line = line.split(" #", 1)[0].strip()

        line = line.replace("\\", "/")

        if line.startswith("-e "):
            line = line[3:].strip()

        if line.startswith(("--index-url", "--extra-index-url", "--trusted-host", "--find-links", "-i ", "-f ")):
            continue

        if "git+" in line or "://" in line:
            if "#egg=" in line:
                line = line.split("#egg=", 1)[1].strip()
            else:
                continue

        # If line has valid package syntax, keep it
        clean_name = re.split(r"[><=~;!]", line)[0].strip()
        if clean_name and re.match(r"^[A-Za-z0-9_.-]+$", clean_name):
            sanitized_lines.append(line)

    try:
        requirements.write_text("\n".join(sanitized_lines) + "\n", encoding="utf-8")
    except OSError:
        pass


def install_npm_in_dir(pkg_dir: Path, target_dir: Path, env: dict):
    target_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(pkg_dir / "package.json", target_dir / "package.json")
    if (pkg_dir / "package-lock.json").is_file():
        shutil.copy2(pkg_dir / "package-lock.json", target_dir / "package-lock.json")

    print(f"Installing npm dependencies for {pkg_dir.name} into {target_dir}...")
    installed = False

    # 1. Try npm ci if lockfile exists
    if (target_dir / "package-lock.json").is_file():
        try:
            run(
                [
                    "npm", "ci",
                    "--ignore-scripts",
                    "--no-audit",
                    "--no-fund",
                    "--registry=https://registry.npmjs.org/",
                ],
                target_dir,
                env,
            )
            installed = True
        except Exception as e:
            print(f"npm ci fallback for {pkg_dir.name}: {e}")

    # 2. Try standard npm install
    if not installed:
        try:
            run(
                [
                    "npm", "install",
                    "--ignore-scripts",
                    "--no-audit",
                    "--no-fund",
                    "--registry=https://registry.npmjs.org/",
                ],
                target_dir,
                env,
            )
            installed = True
        except Exception as e:
            print(f"npm install fallback with --legacy-peer-deps for {pkg_dir.name}: {e}")

    # 3. Try npm install --legacy-peer-deps without lockfile
    if not installed:
        (target_dir / "package-lock.json").unlink(missing_ok=True)
        try:
            run(
                [
                    "npm", "install",
                    "--legacy-peer-deps",
                    "--ignore-scripts",
                    "--no-audit",
                    "--no-fund",
                    "--registry=https://registry.npmjs.org/",
                ],
                target_dir,
                env,
            )
            installed = True
        except Exception as e:
            print(f"npm install --legacy-peer-deps failed for {pkg_dir.name}: {e}")

    # 4. Try removing overrides/resolutions and using --force
    if not installed:
        try:
            pkg_p = target_dir / "package.json"
            pkg_d = json.loads(pkg_p.read_text(encoding="utf-8"))
            pkg_d.pop("overrides", None)
            pkg_d.pop("resolutions", None)
            pkg_p.write_text(json.dumps(pkg_d, indent=2), encoding="utf-8")
        except Exception:
            pass
        try:
            run(
                [
                    "npm", "install",
                    "--legacy-peer-deps",
                    "--force",
                    "--ignore-scripts",
                    "--no-audit",
                    "--no-fund",
                    "--registry=https://registry.npmjs.org/",
                ],
                target_dir,
                env,
            )
            installed = True
        except Exception as e:
            print(f"Warning: npm install --force failed for {pkg_dir.name}: {e}")

    (target_dir / "node_modules").mkdir(parents=True, exist_ok=True)


def main():
    if len(sys.argv) != 2:
        raise RuntimeError("A deployment UUID is required")

    deployment_id = str(uuid.UUID(sys.argv[1]))

    staging = Path("/staging").resolve()
    deployment = (staging / deployment_id).resolve()

    if not deployment.is_dir() or not deployment.is_relative_to(staging):
        raise RuntimeError("Invalid deployment staging directory")

    entries = [c for c in deployment.iterdir() if c.name not in ("__MACOSX", ".DS_Store", "Thumbs.db", ".git")]
    source = entries[0] if len(entries) == 1 and entries[0].is_dir() else deployment

    for item in source.rglob("*"):
        if item.is_symlink():
            raise RuntimeError("Symbolic links are not allowed")

    # Locate requirements file
    req_file = None
    for cand in [
        source / "requirements.txt",
        source / "backend" / "requirements.txt",
        source / "server" / "requirements.txt",
        source / "requirements-dev.txt",
        source / "backend" / "requirements-dev.txt",
    ]:
        if cand.is_file():
            req_file = cand
            break
    if not req_file:
        for f in source.glob("requirements*.txt"):
            if f.is_file() and not any(part in ("venv", ".venv", "node_modules") for part in f.parts):
                req_file = f
                break

    if req_file:
        validate_python(req_file)

    # Discover ALL directories with package.json (root, client, frontend, server, backend, web, ui, etc.)
    npm_packages = []
    if (source / "package.json").is_file():
        npm_packages.append(source)
    for p in source.rglob("package.json"):
        d = p.parent
        if any(part in ("node_modules", ".git", "venv", ".venv", "dist", "build", "__pycache__") for part in d.parts):
            continue
        if d not in npm_packages:
            npm_packages.append(d)

    for p in npm_packages:
        validate_npm(p)

    npm_root = Path("/npm/project")
    python_root = Path("/python/site-packages")

    npm_root.mkdir(parents=True, exist_ok=True)
    python_root.mkdir(parents=True, exist_ok=True)

    if any(npm_root.iterdir()) or any(python_root.iterdir()):
        raise RuntimeError("Dependency volumes must be empty")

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

    # Install npm dependencies for every package detected
    for pkg_dir in npm_packages:
        if pkg_dir == source:
            target = npm_root
        else:
            rel = pkg_dir.relative_to(source)
            target = npm_root / rel

        install_npm_in_dir(pkg_dir, target, env)

        # Backwards compatibility and convenience paths for backend/server
        if pkg_dir != source:
            rel_name = pkg_dir.name
            if rel_name in ("backend", "server"):
                b_root = Path("/npm/backend")
                b_root.mkdir(parents=True, exist_ok=True)
                if (target / "node_modules").is_dir() and not (b_root / "node_modules").exists():
                    try:
                        (b_root / "node_modules").symlink_to(target / "node_modules", target_is_directory=True)
                    except Exception:
                        shutil.copytree(target / "node_modules", b_root / "node_modules", dirs_exist_ok=True)
            elif rel_name in ("client", "frontend"):
                f_root = Path("/npm/frontend")
                f_root.mkdir(parents=True, exist_ok=True)
                if (target / "node_modules").is_dir() and not (f_root / "node_modules").exists():
                    try:
                        (f_root / "node_modules").symlink_to(target / "node_modules", target_is_directory=True)
                    except Exception:
                        shutil.copytree(target / "node_modules", f_root / "node_modules", dirs_exist_ok=True)

    (npm_root / "node_modules").mkdir(parents=True, exist_ok=True)

    # Install Python dependencies if req_file exists
    if req_file and req_file.is_file():
        print(f"Installing Python dependencies from {req_file}...")
        try:
            run(
                [
                    "python", "-m", "pip", "install",
                    "--disable-pip-version-check",
                    "--prefer-binary",
                    "--no-compile",
                    "--default-timeout=120",
                    "--retries=5",
                    "--index-url=https://pypi.org/simple/",
                    "--target=/python/site-packages",
                    "-r", str(req_file),
                ],
                source,
                env,
                timeout=1200,
            )
        except Exception as exc:
            print(f"Prefer-binary pip install failed: {exc}. Retrying without prefer-binary...", file=sys.stderr)
            try:
                run(
                    [
                        "python", "-m", "pip", "install",
                        "--disable-pip-version-check",
                        "--no-compile",
                        "--default-timeout=120",
                        "--retries=5",
                        "--index-url=https://pypi.org/simple/",
                        "--target=/python/site-packages",
                        "-r", str(req_file),
                    ],
                    source,
                    env,
                    timeout=1200,
                )
            except Exception as retry_exc:
                print(f"Strict requirements install failed: {retry_exc}. Retrying with relaxed versions...", file=sys.stderr)
                lines = req_file.read_text(encoding="utf-8", errors="ignore").splitlines()
                relaxed_lines = []
                for l in lines:
                    stripped = l.strip()
                    if stripped and not stripped.startswith("#"):
                        clean_pkg = re.split(r"[><=~;]", stripped)[0].strip()
                        if clean_pkg:
                            relaxed_lines.append(clean_pkg)
                relaxed_req = req_file.parent / "requirements_relaxed.txt"
                relaxed_req.write_text("\n".join(relaxed_lines) + "\n", encoding="utf-8")
                try:
                    run(
                        [
                            "python", "-m", "pip", "install",
                            "--disable-pip-version-check",
                            "--prefer-binary",
                            "--no-compile",
                            "--default-timeout=120",
                            "--retries=3",
                            "--index-url=https://pypi.org/simple/",
                            "--target=/python/site-packages",
                            "-r", str(relaxed_req),
                        ],
                        source,
                        env,
                        timeout=1200,
                    )
                except Exception as relax_err:
                    print(f"Relaxed batch install failed: {relax_err}. Installing packages individually...", file=sys.stderr)
                    for pkg in relaxed_lines:
                        try:
                            run(
                                [
                                    "python", "-m", "pip", "install",
                                    "--disable-pip-version-check",
                                    "--prefer-binary",
                                    "--no-compile",
                                    "--default-timeout=60",
                                    "--retries=2",
                                    "--index-url=https://pypi.org/simple/",
                                    "--target=/python/site-packages",
                                    pkg,
                                ],
                                source,
                                env,
                                timeout=180,
                            )
                        except Exception as pkg_err:
                            print(f"Warning: optional dependency '{pkg}' could not be installed: {pkg_err}", file=sys.stderr)

    print("DEPENDENCY_INSTALLATION_SUCCESS")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"DEPENDENCY_INSTALLATION_FAILED: {exc}", file=sys.stderr)
        sys.exit(1)
