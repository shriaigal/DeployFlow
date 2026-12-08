"""Central registry orchestrating independent framework adapters."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from app.adapters.base import AdapterDetection, BaseFrameworkAdapter
from app.adapters.docker_adapter import DockerAdapter, is_buildpacks_available
from app.adapters.dotnet import DotNetAdapter
from app.adapters.golang import GoAdapter
from app.adapters.java import JavaAdapter
from app.adapters.javascript import JavaScriptAdapter
from app.adapters.other_langs import (
    CppAdapter,
    DartAdapter,
    ElixirAdapter,
    RAdapter,
    ScalaAdapter,
    StaticHtmlAdapter,
)
from app.adapters.php import PhpAdapter
from app.adapters.python_adapter import PythonAdapter
from app.adapters.ruby import RubyAdapter
from app.adapters.rust import RustAdapter

SKIP_DIRS = {"node_modules", ".git", "venv", ".venv", "__pycache__", "dist", "build", "target", "__MACOSX"}


def find_project_root(path: Path) -> Path:
    """Recursively unnest single-child wrapper folders to locate the real project root."""
    current = Path(path)
    markers = {
        "package.json", "requirements.txt", "pyproject.toml", "manage.py", "app.py", "main.py",
        "run.py", "pom.xml", "build.gradle", "build.gradle.kts", "go.mod", "Cargo.toml",
        "composer.json", "Gemfile", "mix.exs", "build.sbt", "pubspec.yaml", "index.html",
    }
    while current.is_dir():
        if any((current / f).is_file() for f in markers):
            return current

        children = [c for c in current.iterdir() if c.name not in SKIP_DIRS and not c.name.startswith(".")]
        subdirs = [
            c for c in children
            if c.is_dir() and c.name not in ("static", "templates", "docs", "tests", "security", "database", "routes")
        ]
        code_files = [
            c for c in children
            if c.is_file() and c.suffix in (".py", ".js", ".ts", ".jsx", ".tsx", ".html", ".java", ".go", ".rs", ".php", ".rb", ".cs")
        ]

        if len(subdirs) == 1 and not code_files:
            current = subdirs[0]
        elif len(children) == 1 and children[0].is_dir():
            current = children[0]
        else:
            break
    return current


class AdapterRegistry:
    """Runs all independent framework adapters and selects the highest-confidence match."""

    def __init__(self, adapters: list[BaseFrameworkAdapter] | None = None):
        self.adapters: list[BaseFrameworkAdapter] = adapters or [
            JavaScriptAdapter(),
            PythonAdapter(),
            JavaAdapter(),
            GoAdapter(),
            RustAdapter(),
            DotNetAdapter(),
            PhpAdapter(),
            RubyAdapter(),
            ElixirAdapter(),
            ScalaAdapter(),
            DartAdapter(),
            RAdapter(),
            CppAdapter(),
            StaticHtmlAdapter(),
            DockerAdapter(),
        ]

    def detect_single(self, root: Path) -> AdapterDetection | None:
        candidates: list[AdapterDetection] = []
        for adapter in self.adapters:
            try:
                res = adapter.detect(root)
                if res is not None:
                    candidates.append(res)
            except Exception:
                continue

        if not candidates:
            return None

        # Highest confidence_score wins; break ties deterministically
        candidates.sort(key=lambda r: r.confidence_score, reverse=True)
        return candidates[0]

    def detect(self, path: Path) -> dict[str, Any]:
        root = find_project_root(Path(path))

        # 1. Check multi-service / monorepo subdirectories (frontend+backend, client+server, etc.)
        if root.is_dir():
            components: list[dict[str, Any]] = []
            service_pairs = [
                ("frontend", "frontend"),
                ("client", "frontend"),
                ("web", "frontend"),
                ("ui", "frontend"),
                ("backend", "backend"),
                ("server", "backend"),
                ("api", "backend"),
            ]
            seen_roles = set()
            for folder, role in service_pairs:
                comp_path = root / folder
                if comp_path.is_dir() and role not in seen_roles:
                    det = self.detect_single(comp_path)
                    if det and det.confidence in ("high", "medium"):
                        seen_roles.add(role)
                        components.append(det.to_component_dict(rel_path=folder))

            # Special case: root fullstack app with frontend/ (e.g., OWASP Juice Shop: root package.json + frontend/angular.json)
            root_det = self.detect_single(root)
            if len(components) == 1 and components[0]["role"] == "frontend" and root_det and root_det.service_role in ("backend", "fullstack"):
                components.append(root_det.to_component_dict(rel_path="."))

            if len(components) >= 2:
                primary = root_det or None
                return {
                    "template": "monorepo",
                    "language": primary.language if primary else "multiple",
                    "framework": primary.framework if primary else "multi-service",
                    "confidence": "high",
                    "confidence_score": 0.95,
                    "adapter": primary.adapter_name if primary else "multi-service",
                    "build_strategy": "adapter",
                    "buildpacks_available": is_buildpacks_available(),
                    "dependency_files": primary.dependency_files if primary else [],
                    "entry_point": primary.entry_point if primary else None,
                    "build_command": primary.build_command if primary else None,
                    "start_command": primary.start_command if primary else None,
                    "port": primary.internal_port if primary else None,
                    "components": components,
                    "services": components,
                    "notes": ["Multiple application services detected."],
                    "root": root.name,
                }

        # 2. Single-service detection
        best = self.detect_single(root)
        if best is not None:
            return {
                "template": best.template,
                "language": best.language,
                "framework": best.framework,
                "confidence": best.confidence,
                "confidence_score": best.confidence_score,
                "adapter": best.adapter_name,
                "package_manager": best.package_manager,
                "runtime_version": best.runtime_version,
                "build_strategy": best.build_strategy,
                "buildpacks_available": is_buildpacks_available(),
                "dependency_files": best.dependency_files,
                "entry_point": best.entry_point,
                "install_command": best.install_command,
                "build_command": best.build_command,
                "build_output": best.build_output,
                "start_command": best.start_command,
                "port": best.internal_port,
                "health_endpoint": best.health_endpoint,
                "required_env_vars": best.required_env_vars,
                "components": [best.to_component_dict(rel_path=".")],
                "services": [best.to_component_dict(rel_path=".")],
                "notes": best.notes,
                "root": root.name,
            }

        # 3. Fallback if nothing matched
        return {
            "template": "python-flask",
            "language": "generic",
            "framework": "auto-scaffold",
            "confidence": "low",
            "confidence_score": 0.20,
            "adapter": "fallback",
            "build_strategy": "adapter",
            "buildpacks_available": is_buildpacks_available(),
            "dependency_files": [],
            "entry_point": "app:app",
            "build_command": "",
            "start_command": "gunicorn -b 0.0.0.0:8000 app:app",
            "port": 8000,
            "components": [{"role": "backend", "framework": "auto-scaffold"}],
            "services": [],
            "notes": ["Universal auto-scaffolded application deployment"],
            "root": root.name,
        }


def detect_project(path: Path) -> dict[str, Any]:
    return AdapterRegistry().detect(path)
