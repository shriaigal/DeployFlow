""".NET / C# framework adapter (ASP.NET Core, Blazor, Minimal APIs)."""
from __future__ import annotations

from pathlib import Path

from app.adapters.base import AdapterDetection, BaseFrameworkAdapter


class DotNetAdapter(BaseFrameworkAdapter):
    name = "dotnet"
    language = "csharp"

    def detect(self, root: Path) -> AdapterDetection | None:
        if not root.is_dir():
            return None

        csproj_files = list(root.glob("*.csproj")) + list(root.glob("*/*.csproj"))
        sln_files = list(root.glob("*.sln"))
        if not csproj_files and not sln_files:
            return None

        target = csproj_files[0] if csproj_files else sln_files[0]
        content = target.read_text(encoding="utf-8", errors="ignore").lower()
        fw = "blazor" if "blazor" in content else ("aspnet-core" if "microsoft.net.sdk.web" in content else "dotnet")
        dep_files = [p.name for p in (csproj_files[:3] + sln_files[:2])]

        return AdapterDetection(
            adapter_name=self.name,
            language="csharp",
            framework=fw,
            template="node-generic",
            confidence="high",
            confidence_score=0.95,
            root_dir=root,
            dependency_files=dep_files,
            package_manager="nuget",
            runtime_version="8.0",
            install_command="dotnet restore",
            build_command="dotnet publish -c Release -o out",
            build_output="out",
            start_command=f"dotnet out/{target.stem}.dll",
            entry_point=target.name,
            internal_port=8080,
            health_endpoint="/",
            signals=[target.name, fw],
        )
