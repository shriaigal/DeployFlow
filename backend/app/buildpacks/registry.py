"""Central BuildpackRegistry orchestrating language and framework detection and planning."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from app.buildpacks.base import BuildPlan, Buildpack, DetectionResult
from app.buildpacks.compose import ComposeBuildpack
from app.buildpacks.dockerfile import DockerfileBuildpack
from app.buildpacks.dotnet import DotNetBuildpack
from app.buildpacks.frontend import FrontendBuildpack
from app.buildpacks.golang import GoBuildpack
from app.buildpacks.java import JavaBuildpack
from app.buildpacks.monorepo import MonorepoBuildpack
from app.buildpacks.node import NodeBuildpack
from app.buildpacks.php import PhpBuildpack
from app.buildpacks.python import PythonBuildpack
from app.buildpacks.ruby import RubyBuildpack
from app.buildpacks.rust import RustBuildpack
from app.buildpacks.static import StaticHtmlBuildpack

SKIP_DIRS = {"node_modules", ".git", "venv", ".venv", "__pycache__", "dist", "build", "target", "__MACOSX"}


def unnest_project_root(path: Path) -> Path:
    """Recursively unnest single-child wrapper directories (e.g. repo-main/ or zip root)."""
    current = Path(path)
    markers = {
        "Dockerfile", "docker-compose.yml", "package.json", "requirements.txt",
        "pyproject.toml", "manage.py", "app.py", "main.py", "pom.xml",
        "build.gradle", "go.mod", "Cargo.toml", "composer.json", "Gemfile",
        "index.html",
    }
    while current.is_dir():
        if any((current / f).is_file() for f in markers):
            return current

        children = [c for c in current.iterdir() if c.name not in SKIP_DIRS and not c.name.startswith(".")]
        subdirs = [c for c in children if c.is_dir()]
        code_files = [c for c in children if c.is_file()]

        if len(subdirs) == 1 and not code_files:
            current = subdirs[0]
        else:
            break
    return current


class BuildpackRegistry:
    """Evaluates all registered buildpacks and produces a single deterministic BuildPlan."""

    def __init__(self):
        leaf_buildpacks: list[Buildpack] = [
            DockerfileBuildpack(),
            ComposeBuildpack(),
            FrontendBuildpack(),
            NodeBuildpack(),
            PythonBuildpack(),
            JavaBuildpack(),
            GoBuildpack(),
            PhpBuildpack(),
            RubyBuildpack(),
            DotNetBuildpack(),
            RustBuildpack(),
            StaticHtmlBuildpack(),
        ]
        self.monorepo_buildpack = MonorepoBuildpack(leaf_buildpacks=leaf_buildpacks)
        self.buildpacks: list[Buildpack] = [
            DockerfileBuildpack(),
            ComposeBuildpack(),
            self.monorepo_buildpack,
            FrontendBuildpack(),
            NodeBuildpack(),
            PythonBuildpack(),
            JavaBuildpack(),
            GoBuildpack(),
            PhpBuildpack(),
            RubyBuildpack(),
            DotNetBuildpack(),
            RustBuildpack(),
            StaticHtmlBuildpack(),
        ]

    def detect_and_plan(self, path: Path) -> BuildPlan:
        root = unnest_project_root(Path(path))

        # Check Dockerfile first (highest priority)
        df_bp = DockerfileBuildpack()
        df_det = df_bp.detect(root)
        if df_det:
            return df_bp.plan(root, df_det)

        # Check Compose next
        comp_bp = ComposeBuildpack()
        comp_det = comp_bp.detect(root)
        if comp_det:
            return comp_bp.plan(root, comp_det)

        # Check Monorepo next
        mono_det = self.monorepo_buildpack.detect(root)
        if mono_det:
            return self.monorepo_buildpack.plan(root, mono_det)

        # Detect across all single buildpacks
        candidates: list[tuple[Buildpack, DetectionResult]] = []
        for bp in self.buildpacks:
            if bp.name in ("dockerfile", "compose", "monorepo"):
                continue
            try:
                det = bp.detect(root)
                if det is not None:
                    candidates.append((bp, det))
            except Exception:
                continue

        if candidates:
            # Pick highest confidence
            candidates.sort(key=lambda item: item[1].confidence, reverse=True)
            chosen_bp, chosen_det = candidates[0]
            plan = chosen_bp.plan(root, chosen_det)
            return plan

        # If no buildpack matched, NEVER falsely report as python-flask auto-scaffold!
        # Return unsupported status with actionable guidance.
        return BuildPlan(
            language="unsupported",
            framework="unsupported",
            runtime_image="",
            status="unsupported",
            unsupported_reason=(
                "No supported application manifest was found (e.g. package.json, requirements.txt, "
                "pom.xml, go.mod, Cargo.toml, composer.json, Gemfile, or Dockerfile). "
                "Please add a manifest or Dockerfile to your repository."
            ),
            notes=["Application framework could not be detected."],
            service_role="backend",
            internal_port=8000,
        )
