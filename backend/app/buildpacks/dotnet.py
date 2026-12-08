""".NET buildpack — ASP.NET Core, Minimal APIs, C#."""
from __future__ import annotations

from pathlib import Path
from app.buildpacks.base import BuildPlan, Buildpack, DetectionResult


class DotNetBuildpack(Buildpack):
    name: str = "dotnet"

    def detect(self, path: Path) -> DetectionResult | None:
        p = Path(path)
        csproj_files = list(p.glob("*.csproj")) + list(p.glob("**/*.csproj"))
        sln_files = list(p.glob("*.sln"))

        if not csproj_files and not sln_files:
            return None

        framework = "aspnet-core"
        signals = [f"Found {csproj_files[0].name if csproj_files else sln_files[0].name}"]
        confidence = 90
        port = 8080
        required_services = []

        try:
            content = csproj_files[0].read_text(encoding="utf-8", errors="ignore").lower() if csproj_files else ""
            if "npgsql" in content or "postgres" in content:
                required_services.append("postgres")
            if "sqlserver" in content or "mssql" in content:
                required_services.append("mssql")
            if "stackexchange.redis" in content or "redis" in content:
                required_services.append("redis")
        except Exception:
            pass

        return DetectionResult(
            buildpack_name=self.name,
            language="csharp",
            framework=framework,
            confidence=confidence,
            service_role="backend",
            dependency_files=[f.name for f in (csproj_files[:2] or sln_files[:1])],
            package_manager="dotnet",
            runtime_version="8.0",
            signals=signals,
            metadata={"framework": framework, "port": port, "required_services": required_services},
        )

    def plan(self, path: Path, detection: DetectionResult) -> BuildPlan:
        port = detection.metadata.get("port", 8080)
        required_services = detection.metadata.get("required_services", [])

        return BuildPlan(
            language="csharp",
            framework="aspnet-core",
            runtime_image="mcr.microsoft.com/dotnet/aspnet:8.0",
            install_command="dotnet restore",
            build_command="dotnet publish -c Release -o /app/publish",
            test_command="dotnet test",
            start_command="dotnet /app/publish/*.dll",
            internal_port=port,
            health_path="/healthz",
            required_services=required_services,
            env_vars={"ASPNETCORE_URLS": f"http://+:{port}", "PORT": str(port)},
            notes=[".NET 8.0 ASP.NET Core application."],
            status="supported",
            buildpack=self.name,
            service_role="backend",
            signals=detection.signals,
        )
