"""Dockerfile buildpack — highest priority when repository ships its own Dockerfile."""
from __future__ import annotations

from pathlib import Path
from app.buildpacks.base import BuildPlan, Buildpack, DetectionResult


class DockerfileBuildpack(Buildpack):
    name: str = "dockerfile"

    def detect(self, path: Path) -> DetectionResult | None:
        p = Path(path)
        dockerfile = None
        for name in ("Dockerfile", "dockerfile", "Dockerfile.prod", "Dockerfile.production"):
            if (p / name).is_file():
                dockerfile = name
                break

        if not dockerfile:
            return None

        # Inspect Dockerfile for exposed port
        port = 8080
        try:
            content = (p / dockerfile).read_text(encoding="utf-8", errors="ignore")
            for line in content.splitlines():
                line = line.strip()
                if line.upper().startswith("EXPOSE"):
                    parts = line.split()
                    if len(parts) >= 2 and parts[1].split("/")[0].isdigit():
                        port = int(parts[1].split("/")[0])
                        break
        except Exception:
            pass

        return DetectionResult(
            buildpack_name=self.name,
            language="docker",
            framework="dockerfile",
            confidence=100,
            service_role="backend",
            dependency_files=[dockerfile],
            signals=[f"Found {dockerfile}"],
            metadata={"dockerfile": dockerfile, "port": port},
        )

    def plan(self, path: Path, detection: DetectionResult) -> BuildPlan:
        dockerfile = detection.metadata.get("dockerfile", "Dockerfile")
        port = detection.metadata.get("port", 8080)
        return BuildPlan(
            language="docker",
            framework="dockerfile",
            runtime_image="custom",
            install_command="",
            build_command=f"docker build -f {dockerfile} -t deployflow-app:latest .",
            test_command="",
            start_command="",
            internal_port=port,
            health_path="/",
            required_services=[],
            env_vars={"PORT": str(port)},
            notes=[f"Repository ships custom {dockerfile}. Building directly with Docker."],
            status="supported",
            buildpack=self.name,
            service_role="backend",
            signals=detection.signals,
        )
