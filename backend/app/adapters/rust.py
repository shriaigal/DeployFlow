"""Rust framework adapter (Actix Web, Axum, Rocket)."""
from __future__ import annotations

from pathlib import Path

from app.adapters.base import AdapterDetection, BaseFrameworkAdapter


class RustAdapter(BaseFrameworkAdapter):
    name = "rust"
    language = "rust"

    def detect(self, root: Path) -> AdapterDetection | None:
        if not root.is_dir():
            return None

        cargo = root / "Cargo.toml"
        if not cargo.is_file():
            return None

        txt = cargo.read_text(encoding="utf-8", errors="ignore").lower()
        fw = "actix-web" if "actix-web" in txt else (
            "axum" if "axum" in txt else (
                "rocket" if "rocket" in txt else "rust"
            )
        )
        dep_files = [f for f in ("Cargo.toml", "Cargo.lock") if (root / f).is_file()]

        return AdapterDetection(
            adapter_name=self.name,
            language="rust",
            framework=fw,
            template="node-generic",
            confidence="high",
            confidence_score=0.95,
            root_dir=root,
            dependency_files=dep_files,
            package_manager="cargo",
            runtime_version="1.80",
            install_command="cargo fetch",
            build_command="cargo build --release",
            build_output="target/release",
            start_command="./target/release/app",
            entry_point="src/main.rs",
            internal_port=8080,
            health_endpoint="/",
            signals=["Cargo.toml", fw],
        )
