"""Node.js backend buildpack — Express, NestJS, Next.js SSR, Nuxt, generic Node."""
from __future__ import annotations

import json
from pathlib import Path
from app.buildpacks.base import BuildPlan, Buildpack, DetectionResult


class NodeBuildpack(Buildpack):
    name: str = "node"

    def detect(self, path: Path) -> DetectionResult | None:
        p = Path(path)
        pkg_file = p / "package.json"
        deno_file = p / "deno.json" if (p / "deno.json").is_file() else p / "deno.jsonc"

        if deno_file.is_file():
            return DetectionResult(
                buildpack_name=self.name,
                language="typescript",
                framework="deno",
                confidence=95,
                service_role="backend",
                dependency_files=[deno_file.name],
                package_manager="deno",
                signals=["Deno configuration detected"],
                metadata={"framework": "deno", "port": 8000, "pkg_mgr": "deno"},
            )

        if not pkg_file.is_file():
            return None

        try:
            pkg = json.loads(pkg_file.read_text(encoding="utf-8", errors="ignore"))
        except Exception:
            return None

        deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
        scripts = pkg.get("scripts", {})

        framework = "node-generic"
        confidence = 70
        signals = []
        port = 8000
        service_role = "backend"

        if "@nestjs/core" in deps:
            framework = "nestjs"
            confidence = 92
            signals.append("NestJS detected")
            port = 3000
        elif "next" in deps:
            framework = "nextjs"
            confidence = 92
            service_role = "fullstack"
            signals.append("Next.js detected")
            port = 3000
        elif "nuxt" in deps:
            framework = "nuxt"
            confidence = 92
            service_role = "fullstack"
            signals.append("Nuxt detected")
            port = 3000
        elif "express" in deps:
            framework = "express"
            confidence = 90
            signals.append("Express.js detected")
            port = 8000
        elif (p / "server.js").is_file() or (p / "index.js").is_file() or (p / "app.js").is_file():
            framework = "node-express"
            confidence = 75
            signals.append("Node server entry point detected")
            port = 8000

        # Detect required backing services
        required_services = []
        deps_str = " ".join(deps.keys()).lower()
        if "pg" in deps or "typeorm" in deps or "prisma" in deps:
            required_services.append("postgres")
        if "mongoose" in deps or "mongodb" in deps:
            required_services.append("mongo")
        if "redis" in deps or "ioredis" in deps:
            required_services.append("redis")
        if "mysql" in deps or "mysql2" in deps:
            required_services.append("mysql")

        pkg_mgr = "npm"
        if (p / "pnpm-lock.yaml").is_file():
            pkg_mgr = "pnpm"
        elif (p / "yarn.lock").is_file():
            pkg_mgr = "yarn"

        return DetectionResult(
            buildpack_name=self.name,
            language="javascript",
            framework=framework,
            confidence=confidence,
            service_role=service_role,
            dependency_files=["package.json"],
            package_manager=pkg_mgr,
            signals=signals,
            metadata={
                "framework": framework,
                "port": port,
                "pkg_mgr": pkg_mgr,
                "scripts": scripts,
                "required_services": required_services,
                "main": pkg.get("main"),
            },
        )

    def plan(self, path: Path, detection: DetectionResult) -> BuildPlan:
        p = Path(path)
        framework = detection.metadata.get("framework", "node-generic")
        port = detection.metadata.get("port", 8000)
        pkg_mgr = detection.metadata.get("pkg_mgr", "npm")
        scripts = detection.metadata.get("scripts", {})
        required_services = detection.metadata.get("required_services", [])
        main_entry = detection.metadata.get("main")

        # Install command
        if pkg_mgr == "yarn":
            install_cmd = "yarn install --frozen-lockfile || yarn install"
            run_cmd = "yarn"
        elif pkg_mgr == "pnpm":
            install_cmd = "pnpm install"
            run_cmd = "pnpm"
        else:
            install_cmd = "npm install --legacy-peer-deps"
            run_cmd = "npm run"

        # Build command
        build_cmd = f"{run_cmd} build" if "build" in scripts else ""

        # Test command
        test_cmd = f"{run_cmd} test" if "test" in scripts else ""

        # Start command
        if "start" in scripts:
            start_script = str(scripts["start"]).strip()
            if start_script.startswith("node ") or start_script.startswith("ts-node "):
                start_cmd = start_script
            else:
                start_cmd = f"{run_cmd} start"
        elif framework == "nextjs":
            start_cmd = "npx next start -p $PORT"
        elif framework == "nestjs":
            start_cmd = "node dist/main.js"
        elif main_entry and (p / main_entry).is_file():
            start_cmd = f"node {main_entry}"
        elif (p / "server.js").is_file():
            start_cmd = "node server.js"
        elif (p / "app.js").is_file():
            start_cmd = "node app.js"
        elif (p / "index.js").is_file():
            start_cmd = "node index.js"
        else:
            start_cmd = "npm start"

        return BuildPlan(
            language="javascript",
            framework=framework,
            runtime_image="node:22-bookworm-slim",
            install_command=install_cmd,
            build_command=build_cmd,
            test_command=test_cmd,
            start_command=start_cmd,
            internal_port=port,
            health_path="/",
            required_services=required_services,
            env_vars={"PORT": str(port), "NODE_ENV": "production"},
            notes=[f"Node.js {framework} service. Managed via {pkg_mgr}."],
            status="supported",
            buildpack=self.name,
            service_role=detection.service_role,
            signals=detection.signals,
        )
