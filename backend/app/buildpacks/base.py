"""Base interfaces and data structures for DeployFlow Buildpacks."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class DetectionResult:
    """Detection findings returned by a Buildpack."""
    buildpack_name: str
    language: str
    framework: str
    confidence: int  # 0 to 100
    service_role: str = "backend"  # "frontend" | "backend" | "fullstack" | "static"
    dependency_files: list[str] = field(default_factory=list)
    package_manager: str | None = None
    runtime_version: str | None = None
    signals: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class BuildPlan:
    """Deterministic build and execution plan consumed by runner and image generator."""
    language: str
    framework: str
    runtime_image: str
    install_command: str = ""
    build_command: str = ""
    test_command: str = ""
    start_command: str = ""
    internal_port: int = 8000
    health_path: str = "/"
    required_services: list[str] = field(default_factory=list)  # ["postgres", "redis", "mongo", "mysql"]
    env_vars: dict[str, str] = field(default_factory=dict)
    static_output_dir: str | None = None
    notes: list[str] = field(default_factory=list)
    status: str = "supported"  # "supported" | "unsupported"
    unsupported_reason: str | None = None
    buildpack: str = ""
    service_role: str = "backend"  # "frontend" | "backend" | "fullstack" | "static"
    components: list[dict[str, Any]] = field(default_factory=list)
    signals: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "language": self.language,
            "framework": self.framework,
            "runtime_image": self.runtime_image,
            "install_command": self.install_command,
            "build_command": self.build_command,
            "test_command": self.test_command,
            "start_command": self.start_command,
            "internal_port": self.internal_port,
            "health_path": self.health_path,
            "required_services": self.required_services,
            "env_vars": self.env_vars,
            "static_output_dir": self.static_output_dir,
            "notes": self.notes,
            "status": self.status,
            "unsupported_reason": self.unsupported_reason,
            "buildpack": self.buildpack,
            "service_role": self.service_role,
            "components": self.components,
            "signals": self.signals,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BuildPlan:
        return cls(
            language=data.get("language", "unknown"),
            framework=data.get("framework", "unknown"),
            runtime_image=data.get("runtime_image", "deployflow-runtime-base:1.0"),
            install_command=data.get("install_command", ""),
            build_command=data.get("build_command", ""),
            test_command=data.get("test_command", ""),
            start_command=data.get("start_command", ""),
            internal_port=data.get("internal_port", 8000),
            health_path=data.get("health_path", "/"),
            required_services=data.get("required_services", []),
            env_vars=data.get("env_vars", {}),
            static_output_dir=data.get("static_output_dir"),
            notes=data.get("notes", []),
            status=data.get("status", "supported"),
            unsupported_reason=data.get("unsupported_reason"),
            buildpack=data.get("buildpack", ""),
            service_role=data.get("service_role", "backend"),
            components=data.get("components", []),
            signals=data.get("signals", []),
        )


class Buildpack(ABC):
    """Abstract interface for all language and framework buildpacks."""
    name: str = "base"

    @abstractmethod
    def detect(self, path: Path) -> DetectionResult | None:
        """Inspect repository root and return DetectionResult if matched, else None."""
        raise NotImplementedError

    @abstractmethod
    def plan(self, path: Path, detection: DetectionResult) -> BuildPlan:
        """Generate deterministic BuildPlan for this buildpack."""
        raise NotImplementedError
