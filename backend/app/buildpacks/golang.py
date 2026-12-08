"""Go buildpack — Gin, Fiber, Echo, standard net/http."""
from __future__ import annotations

from pathlib import Path
from app.buildpacks.base import BuildPlan, Buildpack, DetectionResult


class GoBuildpack(Buildpack):
    name: str = "go"

    def detect(self, path: Path) -> DetectionResult | None:
        p = Path(path)
        mod_file = p / "go.mod"
        if not mod_file.is_file():
            return None

        framework = "go-generic"
        signals = ["Found go.mod"]
        confidence = 90
        port = 8080
        required_services = []

        try:
            content = mod_file.read_text(encoding="utf-8", errors="ignore").lower()
            if "github.com/gin-gonic/gin" in content:
                framework = "gin"
                signals.append("Gin web framework detected")
            elif "github.com/gofiber/fiber" in content:
                framework = "fiber"
                signals.append("Fiber web framework detected")
                port = 3000
            elif "github.com/labstack/echo" in content:
                framework = "echo"
                signals.append("Echo web framework detected")

            if "postgres" in content or "pgx" in content or "pq" in content:
                required_services.append("postgres")
            if "redis" in content:
                required_services.append("redis")
            if "mongo" in content:
                required_services.append("mongo")
            if "mysql" in content:
                required_services.append("mysql")
        except Exception:
            pass

        return DetectionResult(
            buildpack_name=self.name,
            language="go",
            framework=framework,
            confidence=confidence,
            service_role="backend",
            dependency_files=["go.mod"],
            package_manager="go modules",
            signals=signals,
            metadata={"framework": framework, "port": port, "required_services": required_services},
        )

    def plan(self, path: Path, detection: DetectionResult) -> BuildPlan:
        framework = detection.metadata.get("framework", "go-generic")
        port = detection.metadata.get("port", 8080)
        required_services = detection.metadata.get("required_services", [])

        return BuildPlan(
            language="go",
            framework=framework,
            runtime_image="alpine:3.20",
            install_command="go mod download",
            build_command="CGO_ENABLED=0 go build -ldflags=\"-s -w\" -o app .",
            test_command="go test ./...",
            start_command="./app",
            internal_port=port,
            health_path="/",
            required_services=required_services,
            env_vars={"PORT": str(port)},
            notes=[f"Go application ({framework}). Compiled to lightweight static binary."],
            status="supported",
            buildpack=self.name,
            service_role="backend",
            signals=detection.signals,
        )
