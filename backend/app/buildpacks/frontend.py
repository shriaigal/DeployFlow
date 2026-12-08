"""Frontend SPA buildpack — React, Vite, Vue, Angular, Svelte, CRA."""
from __future__ import annotations

import json
from pathlib import Path
from app.buildpacks.base import BuildPlan, Buildpack, DetectionResult


class FrontendBuildpack(Buildpack):
    name: str = "frontend"

    def detect(self, path: Path) -> DetectionResult | None:
        p = Path(path)
        pkg_file = p / "package.json"
        if not pkg_file.is_file():
            return None

        try:
            pkg = json.loads(pkg_file.read_text(encoding="utf-8", errors="ignore"))
        except Exception:
            return None

        deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
        scripts = pkg.get("scripts", {})

        # Differentiate pure frontend from backend Node (Express, Nest)
        is_backend = any(k in deps for k in ("express", "@nestjs/core", "koa", "fastify", "hapi", "@feathersjs/feathers"))
        
        # Check frontend framework indicators
        framework = None
        confidence = 85
        signals = []

        if "vite" in deps:
            framework = "vite"
            signals.append("Vite detected in dependencies")
            if "react" in deps:
                framework = "react-vite"
            elif "vue" in deps:
                framework = "vue-vite"
            elif "svelte" in deps:
                framework = "svelte-vite"
        elif "react-scripts" in deps:
            framework = "create-react-app"
            signals.append("react-scripts detected")
        elif "@angular/core" in deps or (p / "angular.json").is_file():
            framework = "angular"
            signals.append("Angular detected")
        elif "vue" in deps:
            framework = "vue"
            signals.append("Vue detected")
        elif "svelte" in deps:
            framework = "svelte"
            signals.append("Svelte detected")
        elif "react" in deps and not is_backend:
            framework = "react"
            signals.append("React frontend library detected")
        elif "build" in scripts and not is_backend:
            # Generic frontend with build script and index.html
            if (p / "index.html").is_file() or (p / "public" / "index.html").is_file():
                framework = "static-build"
                signals.append("Frontend build script and index.html detected")

        if not framework:
            return None

        # Detect package manager
        pkg_mgr = "npm"
        if (p / "pnpm-lock.yaml").is_file():
            pkg_mgr = "pnpm"
        elif (p / "yarn.lock").is_file():
            pkg_mgr = "yarn"
        elif (p / "bun.lockb").is_file():
            pkg_mgr = "bun"

        # If backend frameworks are also in deps, lower confidence unless it's fullstack
        if is_backend:
            confidence = 60

        return DetectionResult(
            buildpack_name=self.name,
            language="javascript",
            framework=framework,
            confidence=confidence,
            service_role="frontend",
            dependency_files=["package.json"],
            package_manager=pkg_mgr,
            signals=signals,
            metadata={"scripts": scripts, "framework": framework, "pkg_mgr": pkg_mgr},
        )

    def plan(self, path: Path, detection: DetectionResult) -> BuildPlan:
        pkg_mgr = detection.metadata.get("pkg_mgr", "npm")
        scripts = detection.metadata.get("scripts", {})
        framework = detection.metadata.get("framework", "frontend")

        # Determine install command
        if pkg_mgr == "yarn":
            install_cmd = "yarn install --frozen-lockfile || yarn install"
            build_prefix = "yarn run"
            test_cmd = "yarn test --watchAll=false" if "test" in scripts else ""
        elif pkg_mgr == "pnpm":
            install_cmd = "pnpm install"
            build_prefix = "pnpm run"
            test_cmd = "pnpm test" if "test" in scripts else ""
        else:
            install_cmd = "npm install --legacy-peer-deps"
            build_prefix = "npm run"
            test_cmd = "npm test -- --watchAll=false" if "test" in scripts else ""

        # Determine build command
        if "build" in scripts:
            build_cmd = f"{build_prefix} build"
        else:
            build_cmd = ""

        # Determine static output directory
        p = Path(path)
        output_dir = "dist"
        if framework in ("create-react-app", "react") and (p / "build").is_dir():
            output_dir = "build"
        elif framework == "angular":
            output_dir = "dist"

        return BuildPlan(
            language="javascript",
            framework=framework,
            runtime_image="nginx:1.27-alpine",
            install_command=install_cmd,
            build_command=build_cmd,
            test_command=test_cmd,
            start_command="nginx -g 'daemon off;'",
            internal_port=80,
            health_path="/",
            required_services=[],
            env_vars={"PORT": "80"},
            static_output_dir=output_dir,
            notes=[f"Frontend SPA ({framework}). Built with {pkg_mgr} and served via Nginx."],
            status="supported",
            buildpack=self.name,
            service_role="frontend",
            signals=detection.signals,
        )
