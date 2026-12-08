"""Custom Dockerfile & Docker Compose adapter + Buildpacks strategy evaluator."""
from __future__ import annotations

import re
import shutil
from pathlib import Path

from app.adapters.base import AdapterDetection, BaseFrameworkAdapter


def is_buildpacks_available() -> bool:
    """Check whether Cloud Native Buildpacks `pack` CLI is installed locally."""
    return shutil.which("pack") is not None


class DockerAdapter(BaseFrameworkAdapter):
    name = "docker"
    language = "docker"

    def detect(self, root: Path) -> AdapterDetection | None:
        if not root.is_dir():
            return None

        files = {p.name for p in root.iterdir()}
        compose_file = next((f for f in ("docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml") if f in files), None)
        dockerfile = root / "Dockerfile"

        if compose_file:
            return AdapterDetection(
                adapter_name=self.name,
                language="docker",
                framework="docker-compose",
                template="node-generic",
                confidence="high",
                confidence_score=0.70,  # Lower than native framework adapters unless user chooses compose strategy
                root_dir=root,
                dependency_files=[compose_file],
                build_command=f"docker compose -f {compose_file} build",
                start_command=f"docker compose -f {compose_file} up -d",
                entry_point=compose_file,
                internal_port=80,
                build_strategy="compose",
                signals=[compose_file],
                notes=["Docker Compose configuration detected."],
            )

        if dockerfile.is_file():
            content = dockerfile.read_text(encoding="utf-8", errors="ignore")
            port = 80
            m = re.search(r"^\s*EXPOSE\s+(\d+)", content, re.M | re.I)
            if m:
                port = int(m.group(1))
            return AdapterDetection(
                adapter_name=self.name,
                language="docker",
                framework="dockerfile",
                template="node-generic",
                confidence="high",
                confidence_score=0.72,
                root_dir=root,
                dependency_files=["Dockerfile"],
                build_command="docker build .",
                start_command="docker run",
                entry_point="Dockerfile",
                internal_port=port,
                build_strategy="dockerfile",
                signals=["Dockerfile"],
                notes=["Custom Dockerfile detected."],
            )

        return None
