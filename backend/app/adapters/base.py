"""Base classes and data models for DeployFlow universal framework adapters."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class AdapterDetection:
    """Structured result returned by a framework adapter."""

    adapter_name: str
    language: str
    framework: str
    template: str
    confidence: str  # "high" | "medium" | "low"
    confidence_score: float  # 0.0 to 1.0
    root_dir: Path
    dependency_files: list[str] = field(default_factory=list)
    package_manager: str | None = None
    runtime_version: str | None = None
    install_command: str = ""
    build_command: str = ""
    build_output: str | None = None
    start_command: str = ""
    entry_point: str | None = None
    internal_port: int = 8000
    health_endpoint: str = "/"
    required_env_vars: list[str] = field(default_factory=list)
    runtime_image: str = "deployflow-runtime-base:1.0"
    service_role: str = "backend"  # "frontend" | "backend" | "fullstack" | "static"
    build_strategy: str = "adapter"  # "adapter" | "dockerfile" | "compose" | "buildpack"
    signals: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def to_component_dict(self, rel_path: str | None = None) -> dict[str, Any]:
        return {
            "role": self.service_role,
            "path": rel_path or ".",
            "adapter": self.adapter_name,
            "framework": self.framework,
            "language": self.language,
            "confidence": self.confidence,
            "confidence_score": self.confidence_score,
            "package_manager": self.package_manager,
            "runtime_version": self.runtime_version,
            "install_command": self.install_command,
            "build_command": self.build_command,
            "build_output": self.build_output,
            "start_command": self.start_command,
            "port": self.internal_port,
            "health_endpoint": self.health_endpoint,
            "dependency_files": self.dependency_files,
            "entry_point": self.entry_point,
            "required_env_vars": self.required_env_vars,
            "build_strategy": self.build_strategy,
            "signals": self.signals,
        }


class BaseFrameworkAdapter(ABC):
    """Independent framework adapter interface."""

    name: str = "base"
    language: str = "generic"

    @abstractmethod
    def detect(self, root: Path) -> AdapterDetection | None:
        """Inspect `root` (read-only) and return AdapterDetection if matched, else None."""
        raise NotImplementedError
