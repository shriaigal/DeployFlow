"""Rust buildpack — Cargo, Actix Web, Axum, Rocket."""
from __future__ import annotations

from pathlib import Path
from app.buildpacks.base import BuildPlan, Buildpack, DetectionResult


class RustBuildpack(Buildpack):
    name: str = "rust"

    def detect(self, path: Path) -> DetectionResult | None:
        p = Path(path)
        cargo_file = p / "Cargo.toml"
        if not cargo_file.is_file():
            return None

        framework = "rust-generic"
        signals = ["Found Cargo.toml"]
        confidence = 90
        port = 8080
        required_services = []

        try:
            content = cargo_file.read_text(encoding="utf-8", errors="ignore").lower()
            if "actix-web" in content:
                framework = "actix-web"
                signals.append("Actix Web detected")
            elif "axum" in content:
                framework = "axum"
                signals.append("Axum detected")
                port = 3000
            elif "rocket" in content:
                framework = "rocket"
                signals.append("Rocket detected")

            if "sqlx" in content or "diesel" in content:
                if "postgres" in content:
                    required_services.append("postgres")
                if "mysql" in content:
                    required_services.append("mysql")
            if "redis" in content:
                required_services.append("redis")
        except Exception:
            pass

        return DetectionResult(
            buildpack_name=self.name,
            language="rust",
            framework=framework,
            confidence=confidence,
            service_role="backend",
            dependency_files=["Cargo.toml"],
            package_manager="cargo",
            signals=signals,
            metadata={"framework": framework, "port": port, "required_services": required_services},
        )

    def plan(self, path: Path, detection: DetectionResult) -> BuildPlan:
        framework = detection.metadata.get("framework", "rust-generic")
        port = detection.metadata.get("port", 8080)
        required_services = detection.metadata.get("required_services", [])

        return BuildPlan(
            language="rust",
            framework=framework,
            runtime_image="debian:bookworm-slim",
            install_command="",
            build_command="cargo build --release",
            test_command="cargo test",
            start_command="./target/release/app",
            internal_port=port,
            health_path="/",
            required_services=required_services,
            env_vars={"PORT": str(port), "RUST_LOG": "info"},
            notes=[f"Rust application ({framework}). Compiled to native binary."],
            status="supported",
            buildpack=self.name,
            service_role="backend",
            signals=detection.signals,
        )
