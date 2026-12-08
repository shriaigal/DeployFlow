"""Static HTML buildpack — pure static websites with HTML, CSS and JavaScript."""
from __future__ import annotations

from pathlib import Path
from app.buildpacks.base import BuildPlan, Buildpack, DetectionResult


class StaticHtmlBuildpack(Buildpack):
    name: str = "static"

    def detect(self, path: Path) -> DetectionResult | None:
        p = Path(path)
        index = p / "index.html"
        if not index.is_file():
            # Check public/index.html
            index = p / "public" / "index.html"
            if not index.is_file():
                return None

        # If package.json or server manifests exist, prefer other buildpacks
        if (p / "package.json").is_file() or (p / "requirements.txt").is_file() or (p / "go.mod").is_file():
            return None

        return DetectionResult(
            buildpack_name=self.name,
            language="html",
            framework="static",
            confidence=80,
            service_role="static",
            dependency_files=["index.html"],
            signals=["Found static index.html without backend/build manifests"],
        )

    def plan(self, path: Path, detection: DetectionResult) -> BuildPlan:
        p = Path(path)
        output_dir = "."
        if (p / "public" / "index.html").is_file():
            output_dir = "public"

        return BuildPlan(
            language="html",
            framework="static",
            runtime_image="nginx:1.27-alpine",
            install_command="",
            build_command="",
            test_command="",
            start_command="nginx -g 'daemon off;'",
            internal_port=80,
            health_path="/",
            required_services=[],
            env_vars={"PORT": "80"},
            static_output_dir=output_dir,
            notes=["Static HTML/CSS/JS site. Served with Nginx."],
            status="supported",
            buildpack=self.name,
            service_role="static",
            signals=detection.signals,
        )
