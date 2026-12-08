"""Docker Compose buildpack — multi-service orchestration."""
from __future__ import annotations

from pathlib import Path
import re
from app.buildpacks.base import BuildPlan, Buildpack, DetectionResult


class ComposeBuildpack(Buildpack):
    name: str = "compose"

    def detect(self, path: Path) -> DetectionResult | None:
        p = Path(path)
        compose_file = None
        for name in ("docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml"):
            if (p / name).is_file():
                compose_file = name
                break

        if not compose_file:
            return None

        # Inspect compose file to identify required backing services
        services = []
        try:
            content = (p / compose_file).read_text(encoding="utf-8", errors="ignore").lower()
            if "postgres" in content:
                services.append("postgres")
            if "redis" in content:
                services.append("redis")
            if "mongo" in content:
                services.append("mongo")
            if "mysql" in content or "mariadb" in content:
                services.append("mysql")
        except Exception:
            pass

        return DetectionResult(
            buildpack_name=self.name,
            language="docker",
            framework="compose",
            confidence=95,
            service_role="fullstack",
            dependency_files=[compose_file],
            signals=[f"Found {compose_file}"],
            metadata={"compose_file": compose_file, "services": services},
        )

    def plan(self, path: Path, detection: DetectionResult) -> BuildPlan:
        compose_file = detection.metadata.get("compose_file", "docker-compose.yml")
        services = detection.metadata.get("services", [])
        return BuildPlan(
            language="docker",
            framework="compose",
            runtime_image="custom",
            install_command="",
            build_command=f"docker compose -f {compose_file} build",
            test_command="",
            start_command=f"docker compose -f {compose_file} up -d",
            internal_port=80,
            health_path="/",
            required_services=services,
            env_vars={"PORT": "80"},
            notes=[f"Multi-service Docker Compose detected ({compose_file})."],
            status="supported",
            buildpack=self.name,
            service_role="fullstack",
            signals=detection.signals,
        )
