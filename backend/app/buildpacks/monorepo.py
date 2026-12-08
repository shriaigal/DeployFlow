"""Monorepo buildpack — scans all subdirectories for manifests without hardcoded folder names."""
from __future__ import annotations

from pathlib import Path
from typing import Any
from app.buildpacks.base import BuildPlan, Buildpack, DetectionResult

SKIP_DIRS = {"node_modules", ".git", "venv", ".venv", "__pycache__", "dist", "build", "target", "__MACOSX", ".pytest_cache"}


class MonorepoBuildpack(Buildpack):
    name: str = "monorepo"

    def __init__(self, leaf_buildpacks: list[Buildpack] | None = None):
        self.leaf_buildpacks = leaf_buildpacks or []

    def detect(self, path: Path) -> DetectionResult | None:
        p = Path(path)
        if not p.is_dir():
            return None

        components: list[dict[str, Any]] = []

        # Find all direct or 1-level deep subdirectories with manifests
        for sub in sorted(p.iterdir()):
            if not sub.is_dir() or sub.name in SKIP_DIRS or sub.name.startswith("."):
                continue

            for bp in self.leaf_buildpacks:
                try:
                    det = bp.detect(sub)
                    if det and det.confidence >= 70:
                        plan = bp.plan(sub, det)
                        components.append({
                            "path": sub.name,
                            "role": det.service_role,
                            "language": det.language,
                            "framework": det.framework,
                            "buildpack": bp.name,
                            "plan": plan.to_dict(),
                        })
                        break
                except Exception:
                    continue

        # Special case: root fullstack app with a frontend/ subdirectory (e.g. OWASP Juice Shop)
        if len(components) == 1 and components[0]["role"] in ("frontend", "static"):
            for bp in self.leaf_buildpacks:
                if bp.name in ("frontend", "static"):
                    continue
                try:
                    root_det = bp.detect(p)
                    if root_det and root_det.confidence >= 70:
                        root_plan = bp.plan(p, root_det)
                        components.append({
                            "path": ".",
                            "role": root_det.service_role,
                            "language": root_det.language,
                            "framework": root_det.framework,
                            "buildpack": bp.name,
                            "plan": root_plan.to_dict(),
                        })
                        break
                except Exception:
                    continue

        if len(components) < 2:
            return None

        # Sort components so frontend comes first
        components.sort(key=lambda c: 0 if c.get("role") in ("frontend", "static") else 1)

        # Monorepo detected
        signals = [f"Detected {len(components)} independent services: {', '.join(c['path'] for c in components)}"]
        return DetectionResult(
            buildpack_name=self.name,
            language="multiple",
            framework="monorepo",
            confidence=95,
            service_role="fullstack",
            dependency_files=[],
            signals=signals,
            metadata={"components": components},
        )

    def plan(self, path: Path, detection: DetectionResult) -> BuildPlan:
        components = detection.metadata.get("components", [])

        # Find frontend and backend components
        frontend_comp = next((c for c in components if c["role"] in ("frontend", "static")), None)
        backend_comp = next((c for c in components if c["role"] in ("backend", "fullstack")), None)

        required_services = []
        for c in components:
            required_services.extend(c["plan"].get("required_services", []))
        required_services = list(dict.fromkeys(required_services))

        notes = [f"Monorepo with {len(components)} services:"]
        for c in components:
            notes.append(f"- {c['path']} ({c['role']}): {c['framework']}")

        # Primary port
        internal_port = backend_comp["plan"].get("internal_port", 8000) if backend_comp else 80

        return BuildPlan(
            language="multiple",
            framework="monorepo",
            runtime_image="deployflow-runtime-base:1.0",
            install_command="",
            build_command="",
            test_command="",
            start_command="",
            internal_port=internal_port,
            health_path="/",
            required_services=required_services,
            env_vars={"PORT": str(internal_port)},
            notes=notes,
            status="supported",
            buildpack=self.name,
            service_role="fullstack",
            components=components,
            signals=detection.signals,
        )
