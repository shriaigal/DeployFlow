"""Go framework adapter (Gin, Fiber, Echo, Standard Go HTTP)."""
from __future__ import annotations

from pathlib import Path

from app.adapters.base import AdapterDetection, BaseFrameworkAdapter


class GoAdapter(BaseFrameworkAdapter):
    name = "golang"
    language = "go"

    def detect(self, root: Path) -> AdapterDetection | None:
        if not root.is_dir():
            return None

        go_mod = root / "go.mod"
        if not go_mod.is_file():
            return None

        mod_text = go_mod.read_text(encoding="utf-8", errors="ignore").lower()
        fw = "gin" if "github.com/gin-gonic/gin" in mod_text else (
            "fiber" if "github.com/gofiber/fiber" in mod_text else (
                "echo" if "github.com/labstack/echo" in mod_text else "go"
            )
        )
        dep_files = [f for f in ("go.mod", "go.sum") if (root / f).is_file()]

        return AdapterDetection(
            adapter_name=self.name,
            language="go",
            framework=fw,
            template="node-generic",
            confidence="high",
            confidence_score=0.96,
            root_dir=root,
            dependency_files=dep_files,
            package_manager="go",
            runtime_version="1.22",
            install_command="go mod download",
            build_command="go build -o server .",
            build_output="server",
            start_command="./server",
            entry_point="main.go" if (root / "main.go").is_file() else ".",
            internal_port=8080,
            health_endpoint="/",
            signals=["go.mod", fw],
        )
