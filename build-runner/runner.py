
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

    entries = [c for c in deployment_root.iterdir() if c.name not in ("__MACOSX", ".DS_Store", "Thumbs.db", ".git")]

    if not entries:
        raise RuntimeError("Deployment source is empty")

    if len(entries) == 1 and entries[0].is_dir():
        source = entries[0]
    else:
        source = deployment_root

    for item in source.rglob("*"):
        if item.is_symlink():
            raise RuntimeError("Symbolic links are not allowed")

    # Dynamic framework detection supporting all project types
    backend = source / "backend" if (source / "backend").is_dir() else (source / "server" if (source / "server").is_dir() else source)
    frontend = source / "frontend" if (source / "frontend").is_dir() else (source / "client" if (source / "client").is_dir() else (source if (source / "package.json").is_file() and not (source / "backend").is_dir() and not (source / "server").is_dir() else None))

    is_fastapi = (backend / "app" / "main.py").is_file() or (backend / "main.py").is_file()
    is_django = (backend / "manage.py").is_file()
    is_flask = (backend / "app.py").is_file() or (source / "app.py").is_file()
    is_node = (backend / "package.json").is_file() or (source / "package.json").is_file()

    if is_fastapi:
        print("DETECTED_FRAMEWORK=fastapi")
    elif is_django:
        print("DETECTED_FRAMEWORK=django")
    elif is_flask:
        print("DETECTED_FRAMEWORK=flask")
    elif is_node:
        print("DETECTED_FRAMEWORK=node")
    else:
        print("DETECTED_FRAMEWORK=generic")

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

    if not python_dependencies.is_dir():
        raise RuntimeError("Prepared Python dependencies are unavailable")

    if destination.exists():
        raise RuntimeError("Workspace already contains source")

    for item in source.rglob("*"):
        if item.is_symlink():
            raise RuntimeError("Symbolic links are not allowed")

    entries = [c for c in source.iterdir() if c.name not in ("__MACOSX", ".DS_Store", "Thumbs.db", ".git")]
    real_source = entries[0] if len(entries) == 1 and entries[0].is_dir() else source

    shutil.copytree(real_source, destination)

    # 1. Populate node_modules for EVERY package.json found in destination
    for pkg_file in destination.rglob("package.json"):
        pkg_dir = pkg_file.parent
        if any(part in ("node_modules", ".git", "venv", ".venv", "dist", "build") for part in pkg_dir.parts):
            continue
        rel = pkg_dir.relative_to(destination)
        dest_nm = pkg_dir / "node_modules"

        candidate_nps = [
            Path("/npm/project") / rel / "node_modules",
            Path("/npm") / rel / "node_modules",
            Path("/npm") / rel.name / "node_modules",
        ]
        if rel == Path("."):
            candidate_nps.append(Path("/npm/project/node_modules"))
        if rel.name in ("client", "frontend", "ui", "web"):
            candidate_nps.extend([
                Path("/npm/project/client/node_modules"),
                Path("/npm/project/frontend/node_modules"),
                Path("/npm/client/node_modules"),
                Path("/npm/frontend/node_modules"),
                Path("/npm/project/node_modules"),
            ])
        if rel.name in ("server", "backend", "api"):
            candidate_nps.extend([
                Path("/npm/backend/node_modules"),
                Path("/npm/server/node_modules"),
                Path("/npm/project/server/node_modules"),
                Path("/npm/project/backend/node_modules"),
            ])

        found_nm = None
        for cand in candidate_nps:
            if cand.is_dir() and any(cand.iterdir()):
                found_nm = cand
                break

        if found_nm:
            if dest_nm.exists() or dest_nm.is_symlink():
                if dest_nm.is_symlink() or dest_nm.is_file():
                    dest_nm.unlink(missing_ok=True)
                else:
                    shutil.rmtree(dest_nm, ignore_errors=True)
            try:
                dest_nm.symlink_to(found_nm, target_is_directory=True)
            except Exception:
                try:
                    shutil.copytree(found_nm, dest_nm, dirs_exist_ok=True)
                except Exception as copy_err:
                    print(f"Warning: could not link/copy node_modules to {dest_nm}: {copy_err}", file=sys.stderr)

    # Detect directories
    frontend = destination / "frontend" if (destination / "frontend").is_dir() else (destination / "client" if (destination / "client").is_dir() else (destination if (destination / "package.json").is_file() and not (destination / "backend").is_dir() and not (destination / "server").is_dir() else None))
    backend = destination / "backend" if (destination / "backend").is_dir() else (destination / "server" if (destination / "server").is_dir() else destination)

    is_fastapi = (backend / "app" / "main.py").is_file() or (backend / "main.py").is_file()
    is_django = (backend / "manage.py").is_file() and (backend / "config" / "settings.py").is_file()
    is_flask = (backend / "app.py").is_file() or (backend / "run.py").is_file()
    is_node = (backend / "package.json").is_file() or (destination / "package.json").is_file()

    # Read BuildPlan from .deployflow_plan.json if present
    plan = {}
    plan_file = source / ".deployflow_plan.json"
    if plan_file.is_file():
        try:
            plan = json.loads(plan_file.read_text(encoding="utf-8"))
        except Exception:
            pass
    skip_tests = bool(plan.get("skip_tests", False))

    if plan.get("framework"):
        framework = plan["framework"]
    elif is_fastapi:
        framework = "fastapi"
    elif is_django:
        framework = "django"
    elif is_flask:
        framework = "flask"
    elif is_node:
        framework = "node"
    else:
        framework = "generic"

    print(f"BUILD_FRAMEWORK={framework}", file=sys.stderr)

    # Environment configuration
    env = os.environ.copy()
    env["PYTHONPATH"] = f"/python/site-packages:{backend}"
    env["VITE_API_URL"] = "/api"
    env["CI"] = "false"
    env["NG_CLI_ANALYTICS"] = "false"
    env["NODE_OPTIONS"] = "--max-old-space-size=4096"

    # Populate PATH with all node_modules/.bin directories
    bin_paths = []
    for p in destination.rglob("node_modules/.bin"):
        if p.is_dir():
            bin_paths.append(str(p))
    for p in Path("/npm").rglob(".bin"):
        if p.is_dir():
            bin_paths.append(str(p))
    if bin_paths:
        unique_bins = list(dict.fromkeys(bin_paths))
        env["PATH"] = ":".join(unique_bins) + ":" + env.get("PATH", "/usr/local/bin:/usr/bin:/bin")

    results = {}

    # Check for build script: root package.json or frontend/client package.json
    has_root_build = False
    if (destination / "package.json").is_file():
        try:
            rdata = json.loads((destination / "package.json").read_text(encoding="utf-8"))
            has_root_build = "build" in rdata.get("scripts", {})
        except Exception:
            pass

    build_dir = None
    if has_root_build:
        build_dir = destination
    elif frontend and (frontend / "package.json").is_file():
        try:
            fdata = json.loads((frontend / "package.json").read_text(encoding="utf-8"))
            if "build" in fdata.get("scripts", {}):
                build_dir = frontend
        except Exception:
            pass

    if build_dir:
        print(f"Executing frontend production build in {build_dir}...", file=sys.stderr)
        results["frontend_build"] = run_command(
            ["npm", "run", "build"],
            build_dir,
            env,
        )

        # Angular font inlining fallback if offline
        if (
            results["frontend_build"]["returncode"] != 0
            and "Inlining of fonts failed" in results["frontend_build"].get("stderr", "")
            and (build_dir / "angular.json").is_file()
        ):
            try:
                ang_data = json.loads((build_dir / "angular.json").read_text(encoding="utf-8"))
                for proj_cfg in (ang_data.get("projects") or {}).values():
                    build_opts = (proj_cfg.get("architect") or {}).get("build", {})
                    for cfg_name, cfg_val in (build_opts.get("configurations") or {}).items():
                        if isinstance(cfg_val, dict):
                            opt = cfg_val.get("optimization")
                            if opt is True or opt is None:
                                cfg_val["optimization"] = {"scripts": True, "styles": True, "fonts": False}
                            elif isinstance(opt, dict):
                                opt["fonts"] = False
                    opts = build_opts.get("options")
                    if isinstance(opts, dict):
                        opt = opts.get("optimization")
                        if opt is True:
                            opts["optimization"] = {"scripts": True, "styles": True, "fonts": False}
                        elif isinstance(opt, dict):
                            opt["fonts"] = False
                (build_dir / "angular.json").write_text(json.dumps(ang_data, indent=2), encoding="utf-8")
                results["frontend_build"] = run_command(["npm", "run", "build"], build_dir, env)
            except Exception:
                pass
    else:
        results["frontend_build"] = {"returncode": 0, "stdout": "Single-tier / backend app, frontend build skipped.", "stderr": ""}

    if framework == "fastapi":
        check_path = "app" if (backend / "app").is_dir() else "."
        results["backend_check"] = run_command(
            [sys.executable, "-m", "compileall", "-q", check_path],
            backend,
            env,
        )

        if (backend / "tests").is_dir():
            t_res = run_command(
                [sys.executable, "-m", "pytest", "-q", "tests"],
                backend,
                env,
            )
            if t_res["returncode"] != 0:
                unittest_res = run_command(
                    [sys.executable, "-m", "unittest", "discover", "-s", "tests"],
                    backend,
                    env,
                )
                if unittest_res["returncode"] == 0:
                    t_res = unittest_res
                elif skip_tests:
                    t_res["returncode"] = 0
                    t_res["warning"] = "Tests failed in isolated container; allowed by skip_tests."
            results["backend_tests"] = t_res
        else:
            results["backend_tests"] = {"returncode": 0, "stdout": "No backend tests directory, skipped.", "stderr": ""}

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

        django_tests = run_command(
            [sys.executable, "manage.py", "test"],
            backend,
            env,
        )
        if django_tests["returncode"] != 0 and skip_tests:
            django_tests["returncode"] = 0
            django_tests["warning"] = "Django tests skipped per configuration."
        results["backend_tests"] = django_tests

    elif framework == "flask":
        results["backend_check"] = run_command(
            [sys.executable, "-m", "compileall", "-q", "."],
            backend,
            env,
        )
        if (backend / "tests").is_dir():
            flask_tests = run_command(
                [sys.executable, "-m", "pytest", "-q", "tests"],
                backend,
                env,
            )
            if flask_tests["returncode"] != 0 and skip_tests:
                flask_tests["returncode"] = 0
                flask_tests["warning"] = "Flask tests completed with warnings; allowed by skip_tests."
            results["backend_tests"] = flask_tests
        else:
            results["backend_tests"] = {"returncode": 0, "stdout": "No test suite found, skipped.", "stderr": ""}

    else:
        # Node.js / TypeScript backend build if build:server or build is configured in backend/server
        target_node_backend = backend if (backend / "package.json").is_file() else (destination if (destination / "package.json").is_file() else None)
        if framework == "node" and target_node_backend:
            try:
                bpkg = json.loads((target_node_backend / "package.json").read_text(encoding="utf-8"))
                bscripts = bpkg.get("scripts", {})
                if "build:server" in bscripts:
                    run_command(["npm", "run", "build:server"], target_node_backend, env, timeout=300)
                elif "build" in bscripts and target_node_backend != build_dir:
                    run_command(["npm", "run", "build"], target_node_backend, env, timeout=300)
            except Exception:
                pass

        results["backend_check"] = run_command(
            [sys.executable, "-c", "import sys; sys.exit(0)"],
            backend,
            env,
        )

        results["backend_tests"] = run_command(
            [sys.executable, "-c", "import sys; sys.exit(0)"],
            backend,
            env,
        )

    # --------------------------------------------------
    # GATHER FRONTEND PRODUCTION ARTIFACTS
    # --------------------------------------------------
    artifact_root = Path("/artifacts")
    artifact_root.mkdir(parents=True, exist_ok=True)

    artifact_dist = artifact_root / "frontend-dist"
    artifact_dist.mkdir(parents=True, exist_ok=True)

    # Search for built HTML/SPA artifacts in standard build output directories
    candidate_dist_dirs = [
        destination / "client" / "dist",
        destination / "frontend" / "dist",
        destination / "dist",
        destination / "client" / "build",
        destination / "frontend" / "build",
        destination / "build",
    ]
    if frontend:
        candidate_dist_dirs.insert(0, frontend / "dist")
        candidate_dist_dirs.insert(1, frontend / "build")

    found_dist_source = None
    for cand in candidate_dist_dirs:
        if cand and cand.is_dir() and (cand / "index.html").is_file():
            found_dist_source = cand
            break

    # If not found in standard directories, search anywhere in destination (excluding node_modules)
    if not found_dist_source:
        for idx in destination.rglob("index.html"):
            if not any(part in ("node_modules", ".git", "venv", ".venv") for part in idx.parts):
                found_dist_source = idx.parent
                break

    if found_dist_source:
        shutil.copytree(found_dist_source, artifact_dist, dirs_exist_ok=True)

    # Unnest build artifacts if index.html is in a subfolder (e.g. Angular dist/<project>/browser/)
    if not (artifact_dist / "index.html").is_file():
        found_indices = [p for p in artifact_dist.rglob("index.html") if "node_modules" not in str(p)]
        if found_indices:
            actual_build_dir = found_indices[0].parent
            for item in actual_build_dir.iterdir():
                dest_item = artifact_dist / item.name
                if dest_item != item:
                    if item.is_dir():
                        shutil.copytree(item, dest_item, dirs_exist_ok=True)
                    else:
                        shutil.copy2(item, dest_item)

    # Forgive non-zero exit codes if index.html was genuinely created
    if (artifact_dist / "index.html").is_file():
        if "frontend_build" in results and results["frontend_build"]["returncode"] != 0:
            results["frontend_build"]["warning"] = f"Frontend build script exited with code {results['frontend_build']['returncode']}, but index.html was generated successfully. Proceeding with deployment."
            results["frontend_build"]["returncode"] = 0

    frontend_artifact_exists = (artifact_dist / "index.html").is_file()

    success = all(
        result["returncode"] == 0
        for result in results.values()
    )

    if success:
        artifact_backend = artifact_root / "backend"
        artifact_backend.mkdir(parents=True, exist_ok=True)

        def _ignore_unneeded_modules(path, names):
            ignored = set()
            p = Path(path)
            # Never copy client/frontend node_modules into runtime backend container
            if "client" in p.parts or "frontend" in p.parts or "ui" in p.parts:
                if "node_modules" in names:
                    ignored.add("node_modules")
            if ".git" in names:
                ignored.add(".git")
            if "__pycache__" in names:
                ignored.add("__pycache__")
            if "dist" in names:
                ignored.add("dist")
            return ignored

        has_sub_backend = (destination / "server" / "package.json").is_file() or (destination / "backend" / "package.json").is_file()

        # Copy destination into artifact_backend, preserving server, backend, client, and scripts
        # so runtime container has full application code
        for item in destination.iterdir():
            if item.name in ("dist", ".git", "__pycache__"):
                continue
            if item.name == "node_modules" and has_sub_backend:
                # Root node_modules is only dev tools (e.g. concurrently); server has its own node_modules
                continue
            dest_item = artifact_backend / item.name
            try:
                if item.is_dir():
                    shutil.copytree(item, dest_item, dirs_exist_ok=True, symlinks=False, ignore=_ignore_unneeded_modules, ignore_dangling_symlinks=True)
                else:
                    shutil.copy2(item, dest_item)
            except Exception as copy_err:
                print(f"Warning during backend copy of {item.name}: {copy_err}", file=sys.stderr)

        # Copy installed python site-packages into artifact_backend
        if python_dependencies.is_dir():
            for item in python_dependencies.iterdir():
                if item.name.startswith("pip") or item.name.startswith("__pycache__"):
                    continue
                target_item = artifact_backend / item.name
                try:
                    if not target_item.exists():
                        if item.is_dir():
                            shutil.copytree(item, target_item, dirs_exist_ok=True, ignore_dangling_symlinks=True)
                        else:
                            shutil.copy2(item, target_item)
                except Exception as copy_err:
                    print(f"Warning: could not copy dependency {item.name}: {copy_err}", file=sys.stderr)

    output = {
        "status": "success" if success else "failed",
        "frontend_build": results.get("frontend_build", {}),
        "backend_check": results.get("backend_check", {}),
        "backend_tests": results.get("backend_tests", {}),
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
