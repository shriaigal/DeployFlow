
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path


def run_command(command, cwd, env, timeout=300):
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

    return {
        "returncode": result.returncode,
        "stdout": result.stdout[-30000:],
        "stderr": result.stderr[-30000:],
    }
def prepare_source(deployment_id):
    import uuid

    deployment_id = str(uuid.UUID(deployment_id))

    staging_root = Path("/staging").resolve()
    deployment_root = (staging_root / deployment_id).resolve()
    destination = Path("/input").resolve()

    if not deployment_root.is_dir():
        raise RuntimeError("Deployment staging directory is missing")

    if not destination.is_dir():
        raise RuntimeError("Source volume is unavailable")

    if any(destination.iterdir()):
        raise RuntimeError("Source volume must be empty")

    if not deployment_root.is_relative_to(staging_root):
        raise RuntimeError("Invalid staging path")

    entries = list(deployment_root.iterdir())

    if not entries:
        raise RuntimeError("Deployment source is empty")

    if len(entries) == 1 and entries[0].is_dir():
        source = entries[0]
    else:
        source = deployment_root

    for item in source.rglob("*"):
        if item.is_symlink():
            raise RuntimeError("Symbolic links are not allowed")

    if not (source / "frontend" / "package.json").is_file():
        raise RuntimeError("Frontend package.json is missing")

    if not (source / "backend" / "requirements.txt").is_file():
        raise RuntimeError("Backend requirements.txt is missing")

    backend = source / "backend"

    is_fastapi = (
        (backend / "app" / "main.py").is_file()
        and (backend / "tests").is_dir()
    )

    is_django = (
        (backend / "manage.py").is_file()
        and (backend / "config" / "settings.py").is_file()
    )

    if not (is_fastapi or is_django):
        raise RuntimeError(
            "Unsupported backend. Expected FastAPI or Django structure."
        )

    if is_fastapi:
        print("DETECTED_FRAMEWORK=fastapi")
    else:
        print("DETECTED_FRAMEWORK=django")

    for item in source.iterdir():
        target = destination / item.name

        if item.is_dir():
            shutil.copytree(item, target)
        else:
            shutil.copy2(item, target)

    print("SOURCE_PREPARATION_SUCCESS")

def main():
    source = Path("/input").resolve()
    workspace = Path("/workspace").resolve()
    destination = workspace / "source"

    npm_dependencies = Path("/npm/project/node_modules")
    python_dependencies = Path("/python/site-packages")

    if not source.is_dir():
        raise RuntimeError("Deployment source is unavailable")

    if not npm_dependencies.is_dir():
        raise RuntimeError("Prepared npm dependencies are unavailable")

    if not python_dependencies.is_dir():
        raise RuntimeError("Prepared Python dependencies are unavailable")

    if destination.exists():
        raise RuntimeError("Workspace already contains source")

    for item in source.rglob("*"):
        if item.is_symlink():
            raise RuntimeError("Symbolic links are not allowed")

    shutil.copytree(source, destination)

    frontend = destination / "frontend"
    backend = destination / "backend"

    if not (frontend / "package.json").is_file():
        raise RuntimeError("Frontend package.json is missing")

    if not (backend / "requirements.txt").is_file():
        raise RuntimeError("Backend requirements.txt is missing")

    is_fastapi = (
        (backend / "app" / "main.py").is_file()
        and (backend / "tests").is_dir()
    )

    is_django = (
        (backend / "manage.py").is_file()
        and (backend / "config" / "settings.py").is_file()
    )

    if not (is_fastapi or is_django):
        raise RuntimeError("Unsupported backend framework")

    framework = "fastapi" if is_fastapi else "django"

    print(f"BUILD_FRAMEWORK={framework}", file=sys.stderr)

    # Use the previously prepared offline dependencies.
    (frontend / "node_modules").symlink_to(
        npm_dependencies,
        target_is_directory=True,
    )

    env = os.environ.copy()
    env["PYTHONPATH"] = f"/python/site-packages:{backend}"

    results = {}

    # Frontend production build.
    results["frontend_build"] = run_command(
        ["npm", "run", "build"],
        frontend,
        env,
    )

    if framework == "fastapi":
        results["backend_check"] = run_command(
            [sys.executable, "-m", "compileall", "-q", "app"],
            backend,
            env,
        )

        results["backend_tests"] = run_command(
            [sys.executable, "-m", "pytest", "-q", "tests"],
            backend,
            env,
        )

    elif framework == "django":
        test_settings = backend / "deployflow_test_settings.py"

        test_settings.write_text(
            "from config.settings import *\n"
            "DATABASES = {\n"
            "    'default': {\n"
            "        'ENGINE': 'django.db.backends.sqlite3',\n"
            "        'NAME': '/tmp/deployflow-django-test.sqlite3',\n"
            "    }\n"
            "}\n",
            encoding="utf-8",
        )

        env["DJANGO_SETTINGS_MODULE"] = "deployflow_test_settings"
        env["DJANGO_SECRET_KEY"] = "deployflow-isolated-build-test-key"
        env["DJANGO_DEBUG"] = "True"

        results["backend_check"] = run_command(
            [sys.executable, "manage.py", "check"],
            backend,
            env,
        )

        results["backend_tests"] = run_command(
            [sys.executable, "manage.py", "test", "employees"],
            backend,
            env,
        )

    success = all(
    result["returncode"] == 0
    for result in results.values()
    )

    artifact_root = Path("/artifacts")
    artifact_root.mkdir(parents=True, exist_ok=True)

    frontend_dist = frontend / "dist"
    artifact_dist = artifact_root / "frontend-dist"

    frontend_artifact_exists = (
        frontend_dist / "index.html"
    ).is_file()

    if success and frontend_artifact_exists:
        shutil.copytree(frontend_dist, artifact_dist)

    output = {
        "status": "success" if success else "failed",
        "frontend_build": results["frontend_build"],
        "backend_check": results["backend_check"],
        "backend_tests": results["backend_tests"],
        "frontend_artifact_exists": frontend_artifact_exists,
        "artifacts": {
            "frontend_dist": (
                str(artifact_dist)
                if artifact_dist.exists()
                else None
            )
        },
    }

    (artifact_root / "build-results.json").write_text(
        json.dumps(output, indent=2),
        encoding="utf-8",
    )

    print(json.dumps(output, indent=2))

    if not success:
        raise SystemExit(1)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "prepare-source":
        prepare_source(sys.argv[2])
    else:
        main()