"""Python framework adapter (Django, FastAPI, Flask, Streamlit, Gradio, Sanic, Tornado, Generic)."""
from __future__ import annotations

import re
from pathlib import Path

from app.adapters.base import AdapterDetection, BaseFrameworkAdapter

SKIP_DIRS = {"node_modules", ".git", "venv", ".venv", "__pycache__", "dist", "build", "target", "__MACOSX"}
MAX_FILE_BYTES = 512 * 1024
MAX_PY_FILES = 400


def _read(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8", errors="ignore")[:MAX_FILE_BYTES]
    except OSError:
        return ""


def _py_files(root: Path):
    n = 0
    for p in sorted(root.rglob("*.py")):
        if any(part in SKIP_DIRS for part in p.relative_to(root).parts):
            continue
        yield p
        n += 1
        if n >= MAX_PY_FILES:
            return


def _dotted(root: Path, p: Path) -> str:
    return ".".join(p.relative_to(root).with_suffix("").parts)


def _find_py_app(root: Path, ctor: str) -> str | None:
    pat = re.compile(rf"^(\w+)\s*(?::[^=]+)?=\s*{ctor}\(", re.M)
    for p in _py_files(root):
        m = pat.search(_read(p))
        if m:
            return f"{_dotted(root, p)}:{m.group(1)}"
    return None


class PythonAdapter(BaseFrameworkAdapter):
    name = "python"
    language = "python"

    def detect(self, root: Path) -> AdapterDetection | None:
        if not root.is_dir():
            return None

        files = {p.name for p in root.iterdir()}
        dep_files = sorted(
            n for n in files
            if n in {"requirements.txt", "pyproject.toml", "Pipfile", "poetry.lock", "uv.lock", "setup.py"}
        )

        # Only treat as Python if there are top-level Python manifests/entrypoints
        # OR Python source files without a competing higher-priority manifest (package.json, pom.xml, etc.)
        all_py = list(_py_files(root))
        has_py_entry = any(
            (root / f).is_file()
            for f in ("app.py", "main.py", "manage.py", "wsgi.py", "asgi.py", "run.py", "server.py")
        )
        if not dep_files and not has_py_entry and not all_py:
            return None

        py_text = (
            _read(root / "requirements.txt")
            + "\n"
            + _read(root / "pyproject.toml")
            + "\n"
            + _read(root / "Pipfile")
        ).lower()

        sample_text = py_text
        for p in all_py[:20]:
            sample_text += "\n" + _read(p).lower()

        pm = "uv" if "uv.lock" in files else (
            "poetry" if "poetry.lock" in files else (
                "pipenv" if "Pipfile" in files else "pip"
            )
        )
        install_cmd = "pip install -r requirements.txt" if "requirements.txt" in files else (
            "poetry install --no-interaction" if pm == "poetry" else "pip install ."
        )

        # Confidence is lower if there are no dependency files and no top-level python entrypoint
        base_score = 0.95 if (dep_files or has_py_entry) else 0.50

        if "manage.py" in files or "django" in py_text:
            target = None
            if "manage.py" in files:
                m = re.search(r"DJANGO_SETTINGS_MODULE['\"]?\s*,\s*['\"]([\w.]+)\.settings", _read(root / "manage.py"))
                target = f"{m.group(1)}.wsgi:application" if m else None
            if not target:
                for p in all_py:
                    if p.name == "wsgi.py":
                        target = f"{p.parent.name}.wsgi:application"
                        break
            target = target or "config.wsgi:application"
            return AdapterDetection(
                adapter_name=self.name,
                language="python",
                framework="django",
                template="python-django",
                confidence="high",
                confidence_score=min(0.98, base_score + 0.03),
                root_dir=root,
                dependency_files=dep_files,
                package_manager=pm,
                runtime_version="3.12",
                install_command=install_cmd,
                start_command=f"gunicorn -b 0.0.0.0:8000 {target}",
                entry_point=target,
                internal_port=8000,
                health_endpoint="/",
                signals=["manage.py / django"],
            )

        if "fastapi" in py_text or any("fastapi" in _read(p).lower() for p in all_py[:10]):
            target = _find_py_app(root, "FastAPI") or "main:app"
            return AdapterDetection(
                adapter_name=self.name,
                language="python",
                framework="fastapi",
                template="python-fastapi",
                confidence="high",
                confidence_score=base_score,
                root_dir=root,
                dependency_files=dep_files,
                package_manager=pm,
                runtime_version="3.12",
                install_command=install_cmd,
                start_command=f"uvicorn {target} --host 0.0.0.0 --port 8000",
                entry_point=target,
                internal_port=8000,
                health_endpoint="/docs",
                signals=["fastapi"],
            )

        if "streamlit" in sample_text:
            entry = "app.py" if (root / "app.py").is_file() else "main.py"
            return AdapterDetection(
                adapter_name=self.name,
                language="python",
                framework="streamlit",
                template="python-flask",
                confidence="high",
                confidence_score=base_score,
                root_dir=root,
                dependency_files=dep_files,
                package_manager=pm,
                runtime_version="3.12",
                install_command=install_cmd,
                start_command=f"streamlit run {entry} --server.port 8000 --server.address 0.0.0.0",
                entry_point=entry,
                internal_port=8000,
                health_endpoint="/",
                signals=["streamlit"],
            )

        if "gradio" in sample_text:
            entry = "app.py" if (root / "app.py").is_file() else "main.py"
            return AdapterDetection(
                adapter_name=self.name,
                language="python",
                framework="gradio",
                template="python-flask",
                confidence="high",
                confidence_score=base_score,
                root_dir=root,
                dependency_files=dep_files,
                package_manager=pm,
                runtime_version="3.12",
                install_command=install_cmd,
                start_command=f"python3 {entry}",
                entry_point=entry,
                internal_port=8000,
                health_endpoint="/",
                signals=["gradio"],
            )

        if "sanic" in py_text:
            target = _find_py_app(root, "Sanic") or "app:app"
            return AdapterDetection(
                adapter_name=self.name,
                language="python",
                framework="sanic",
                template="python-flask",
                confidence="high",
                confidence_score=base_score,
                root_dir=root,
                dependency_files=dep_files,
                package_manager=pm,
                runtime_version="3.12",
                install_command=install_cmd,
                start_command=f"sanic {target} --host 0.0.0.0 --port 8000",
                entry_point=target,
                internal_port=8000,
                health_endpoint="/",
                signals=["sanic"],
            )

        if "tornado" in py_text:
            entry = "app.py" if (root / "app.py").is_file() else "main.py"
            return AdapterDetection(
                adapter_name=self.name,
                language="python",
                framework="tornado",
                template="python-flask",
                confidence="high",
                confidence_score=base_score,
                root_dir=root,
                dependency_files=dep_files,
                package_manager=pm,
                runtime_version="3.12",
                install_command=install_cmd,
                start_command=f"python3 {entry}",
                entry_point=entry,
                internal_port=8000,
                health_endpoint="/",
                signals=["tornado"],
            )

        if "flask" in py_text or any("flask" in _read(p).lower() for p in all_py[:10]):
            target = _find_py_app(root, "Flask") or ("run:app" if (root / "run.py").is_file() else "app:app")
            return AdapterDetection(
                adapter_name=self.name,
                language="python",
                framework="flask",
                template="python-flask",
                confidence="high",
                confidence_score=base_score,
                root_dir=root,
                dependency_files=dep_files,
                package_manager=pm,
                runtime_version="3.12",
                install_command=install_cmd,
                start_command=f"gunicorn -b 0.0.0.0:8000 {target}",
                entry_point=target,
                internal_port=8000,
                health_endpoint="/",
                signals=["flask"],
            )

        # Generic Python
        entry = next((f for f in ("app.py", "main.py", "run.py", "server.py") if (root / f).is_file()), None)
        if entry or dep_files:
            return AdapterDetection(
                adapter_name=self.name,
                language="python",
                framework="python",
                template="python-flask",
                confidence="medium",
                confidence_score=0.72 if entry else 0.55,
                root_dir=root,
                dependency_files=dep_files,
                package_manager=pm,
                runtime_version="3.12",
                install_command=install_cmd,
                start_command=f"python3 {entry or 'main.py'}",
                entry_point=entry or "main.py",
                internal_port=8000,
                health_endpoint="/",
                signals=["python files"],
            )

        return None
