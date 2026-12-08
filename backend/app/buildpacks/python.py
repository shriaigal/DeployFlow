"""Python buildpack — Flask, FastAPI, Django, Streamlit, generic WSGI/ASGI."""
from __future__ import annotations

import re
from pathlib import Path
from app.buildpacks.base import BuildPlan, Buildpack, DetectionResult


class PythonBuildpack(Buildpack):
    name: str = "python"

    def detect(self, path: Path) -> DetectionResult | None:
        p = Path(path)
        indicators = ["requirements.txt", "pyproject.toml", "Pipfile", "setup.py", "manage.py", "app.py", "main.py"]
        found = [f for f in indicators if (p / f).is_file()]

        # Check for python source files
        py_files = list(p.glob("*.py"))
        if not found and not py_files:
            return None

        # Exclude stray single python helper inside a primarily JS/Go repo
        if not found and len(py_files) == 1 and (p / "package.json").is_file():
            return None

        signals = []
        framework = "python-generic"
        confidence = 75
        port = 8000
        health_path = "/"
        required_services = []

        content = ""
        for fn in ("requirements.txt", "pyproject.toml", "Pipfile"):
            fpath = p / fn
            if fpath.is_file():
                try:
                    content += "\n" + fpath.read_text(encoding="utf-8", errors="ignore").lower()
                except Exception:
                    pass

        # Also inspect code files
        code_content = ""
        for pyf in ("manage.py", "app.py", "main.py", "server.py", "run.py"):
            fpath = p / pyf
            if fpath.is_file():
                try:
                    code_content += "\n" + fpath.read_text(encoding="utf-8", errors="ignore")
                except Exception:
                    pass

        # Detect Framework
        if (p / "manage.py").is_file() or "django" in content:
            framework = "django"
            port = 8000
            confidence = 90
            signals.append("Django detected (manage.py or dependency)")
        elif "fastapi" in content or "fastapi" in code_content.lower():
            framework = "fastapi"
            port = 8000
            confidence = 90
            signals.append("FastAPI detected")
        elif "streamlit" in content or "import streamlit" in code_content:
            framework = "streamlit"
            port = 8501
            confidence = 90
            signals.append("Streamlit detected")
        elif "flask" in content or "flask" in code_content.lower():
            framework = "flask"
            port = 8000
            confidence = 90
            signals.append("Flask detected")

        # Detect required backing services
        combined = content + "\n" + code_content.lower()
        if "psycopg" in combined or "postgresql" in combined or "postgres" in combined:
            required_services.append("postgres")
        if "pymongo" in combined or "motor" in combined or "mongodb" in combined:
            required_services.append("mongo")
        if "redis" in combined:
            required_services.append("redis")
        if "mysqlclient" in combined or "pymysql" in combined or "mysql" in combined:
            required_services.append("mysql")

        pkg_mgr = "pip"
        if (p / "poetry.lock").is_file() or "[tool.poetry]" in content:
            pkg_mgr = "poetry"
        elif (p / "Pipfile").is_file():
            pkg_mgr = "pipenv"

        return DetectionResult(
            buildpack_name=self.name,
            language="python",
            framework=framework,
            confidence=confidence,
            service_role="backend",
            dependency_files=found,
            package_manager=pkg_mgr,
            runtime_version="3.12",
            signals=signals,
            metadata={
                "framework": framework,
                "port": port,
                "health_path": health_path,
                "required_services": required_services,
                "pkg_mgr": pkg_mgr,
            },
        )

    def plan(self, path: Path, detection: DetectionResult) -> BuildPlan:
        p = Path(path)
        framework = detection.metadata.get("framework", "python-generic")
        port = detection.metadata.get("port", 8000)
        pkg_mgr = detection.metadata.get("pkg_mgr", "pip")
        required_services = detection.metadata.get("required_services", [])

        if pkg_mgr == "poetry":
            install_cmd = "poetry install --no-interaction"
            test_cmd = "poetry run pytest"
        elif pkg_mgr == "pipenv":
            install_cmd = "pipenv install --deploy"
            test_cmd = "pipenv run pytest"
        else:
            req_file = "requirements.txt" if (p / "requirements.txt").is_file() else ""
            install_cmd = f"pip install -r {req_file}" if req_file else "pip install ."
            test_cmd = "pytest"

        # Determine start command and app entry point
        if framework == "django":
            start_cmd = f"python manage.py runserver 0.0.0.0:{port}"
        elif framework == "fastapi":
            entry = "main:app" if (p / "main.py").is_file() else "app:app"
            start_cmd = f"uvicorn {entry} --host 0.0.0.0 --port {port}"
        elif framework == "streamlit":
            target = "app.py" if (p / "app.py").is_file() else "main.py"
            start_cmd = f"streamlit run {target} --server.port {port} --server.address 0.0.0.0"
        elif framework == "flask":
            # Detect app object
            entry = "app:app"
            if (p / "wsgi.py").is_file():
                entry = "wsgi:app"
            elif (p / "main.py").is_file() and not (p / "app.py").is_file():
                entry = "main:app"
            start_cmd = f"gunicorn -b 0.0.0.0:{port} {entry}"
        else:
            entry = "app.py" if (p / "app.py").is_file() else "main.py"
            start_cmd = f"python {entry}"

        env_vars = {"PORT": str(port), "PYTHONUNBUFFERED": "1"}
        if framework == "django":
            env_vars["DJANGO_SETTINGS_MODULE"] = "core.settings"

        return BuildPlan(
            language="python",
            framework=framework,
            runtime_image="python:3.12-slim",
            install_command=install_cmd,
            build_command="",
            test_command=test_cmd,
            start_command=start_cmd,
            internal_port=port,
            health_path="/",
            required_services=required_services,
            env_vars=env_vars,
            notes=[f"Python {framework} application. Managed via {pkg_mgr}."],
            status="supported",
            buildpack=self.name,
            service_role="backend",
            signals=detection.signals,
        )
