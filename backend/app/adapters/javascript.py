"""JavaScript / TypeScript / Bun / Deno framework adapter."""
from __future__ import annotations

import json
import re
from pathlib import Path

from app.adapters.base import AdapterDetection, BaseFrameworkAdapter

SAFE_JS_MAIN = re.compile(r"^[\w./-]+\.(?:js|mjs|cjs|ts)$")


def _read_text(path: Path, max_bytes: int = 262144) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="ignore")[:max_bytes]
    except OSError:
        return ""


class JavaScriptAdapter(BaseFrameworkAdapter):
    name = "javascript"
    language = "javascript"

    def detect(self, root: Path) -> AdapterDetection | None:
        if not root.is_dir():
            return None

        files = {p.name for p in root.iterdir()}
        has_pkg = "package.json" in files
        has_deno = "deno.json" in files or "deno.jsonc" in files
        has_bun_lock = "bun.lock" in files or "bun.lockb" in files

        if has_deno:
            deps = [f for f in ("deno.json", "deno.jsonc") if f in files]
            entry = "main.ts" if "main.ts" in files else ("server.ts" if "server.ts" in files else "index.ts")
            return AdapterDetection(
                adapter_name=self.name,
                language="typescript",
                framework="deno",
                template="node-generic",
                confidence="high",
                confidence_score=0.95,
                root_dir=root,
                dependency_files=deps,
                package_manager="deno",
                runtime_version="2.x",
                install_command="deno cache " + entry,
                build_command="",
                start_command=f"deno run --allow-net --allow-env --allow-read {entry}",
                entry_point=entry,
                internal_port=8000,
                health_endpoint="/",
                service_role="backend",
                signals=["deno.json"],
            )

        if not has_pkg:
            # Check for loose JS server files only if no other language manifest exists
            for cand in ("server.js", "index.js", "app.js", "main.js"):
                if cand in files:
                    return AdapterDetection(
                        adapter_name=self.name,
                        language="javascript",
                        framework="node",
                        template="node-generic",
                        confidence="medium",
                        confidence_score=0.65,
                        root_dir=root,
                        dependency_files=[],
                        package_manager="npm",
                        runtime_version="22",
                        install_command="",
                        build_command="",
                        start_command=f"node {cand}",
                        entry_point=cand,
                        internal_port=8000,
                        health_endpoint="/",
                        service_role="backend",
                        signals=[cand],
                    )
            return None

        try:
            pkg = json.loads(_read_text(root / "package.json"))
        except json.JSONDecodeError:
            pkg = {}

        deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
        scripts = pkg.get("scripts", {}) if isinstance(pkg.get("scripts"), dict) else {}
        dep_files = [
            f for f in ("package.json", "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "bun.lock", "bun.lockb")
            if f in files
        ]

        pm = "npm"
        if has_bun_lock:
            pm = "bun"
        elif "pnpm-lock.yaml" in files:
            pm = "pnpm"
        elif "yarn.lock" in files:
            pm = "yarn"

        install_cmd = "bun install" if pm == "bun" else (
            "pnpm install --frozen-lockfile" if pm == "pnpm" else (
                "yarn install --frozen-lockfile" if pm == "yarn" else (
                    "npm ci" if "package-lock.json" in files else "npm install"
                )
            )
        )

        is_ts = "typescript" in deps or "tsconfig.json" in files
        lang = "typescript" if is_ts else "javascript"

        # Detect specific JS/TS frameworks
        if "next" in deps or any(f.startswith("next.config.") for f in files):
            return AdapterDetection(
                adapter_name=self.name,
                language=lang,
                framework="nextjs",
                template="node-generic",
                confidence="high",
                confidence_score=0.96,
                root_dir=root,
                dependency_files=dep_files,
                package_manager=pm,
                runtime_version="22",
                install_command=install_cmd,
                build_command=f"{pm} run build",
                build_output=".next",
                start_command=f"{pm} run start",
                entry_point="package.json",
                internal_port=3000,
                health_endpoint="/",
                service_role="fullstack",
                signals=["next in package.json"],
            )

        if "nuxt" in deps or any(f.startswith("nuxt.config.") for f in files):
            return AdapterDetection(
                adapter_name=self.name,
                language=lang,
                framework="nuxt",
                template="node-generic",
                confidence="high",
                confidence_score=0.95,
                root_dir=root,
                dependency_files=dep_files,
                package_manager=pm,
                runtime_version="22",
                install_command=install_cmd,
                build_command=f"{pm} run build",
                build_output=".output",
                start_command="node .output/server/index.mjs",
                entry_point=".output/server/index.mjs",
                internal_port=3000,
                health_endpoint="/",
                service_role="fullstack",
                signals=["nuxt in package.json"],
            )

        if "@angular/core" in deps or "angular.json" in files:
            return AdapterDetection(
                adapter_name=self.name,
                language="typescript",
                framework="angular",
                template="react-vite",
                confidence="high",
                confidence_score=0.96,
                root_dir=root,
                dependency_files=dep_files,
                package_manager=pm,
                runtime_version="22",
                install_command=install_cmd,
                build_command=f"{pm} run build",
                build_output="dist",
                start_command="nginx (serves dist/)",
                entry_point="angular.json",
                internal_port=80,
                health_endpoint="/",
                service_role="frontend",
                signals=["@angular/core / angular.json"],
            )

        if "@nestjs/core" in deps or "nest-cli.json" in files:
            return AdapterDetection(
                adapter_name=self.name,
                language="typescript",
                framework="nestjs",
                template="node-generic",
                confidence="high",
                confidence_score=0.95,
                root_dir=root,
                dependency_files=dep_files,
                package_manager=pm,
                runtime_version="22",
                install_command=install_cmd,
                build_command=f"{pm} run build",
                build_output="dist",
                start_command="node dist/main.js",
                entry_point="dist/main.js",
                internal_port=3000,
                health_endpoint="/",
                service_role="backend",
                signals=["@nestjs/core"],
            )

        if "astro" in deps or any(f.startswith("astro.config.") for f in files):
            return AdapterDetection(
                adapter_name=self.name,
                language=lang,
                framework="astro",
                template="react-vite",
                confidence="high",
                confidence_score=0.93,
                root_dir=root,
                dependency_files=dep_files,
                package_manager=pm,
                runtime_version="22",
                install_command=install_cmd,
                build_command=f"{pm} run build",
                build_output="dist",
                start_command="nginx (serves dist/)",
                internal_port=80,
                service_role="frontend",
                signals=["astro"],
            )

        if "svelte" in deps or "@sveltejs/kit" in deps:
            fw = "sveltekit" if "@sveltejs/kit" in deps else "svelte"
            return AdapterDetection(
                adapter_name=self.name,
                language=lang,
                framework=fw,
                template="react-vite",
                confidence="high",
                confidence_score=0.93,
                root_dir=root,
                dependency_files=dep_files,
                package_manager=pm,
                runtime_version="22",
                install_command=install_cmd,
                build_command=f"{pm} run build",
                build_output="build" if fw == "sveltekit" else "dist",
                start_command="nginx (serves dist/)",
                internal_port=80,
                service_role="frontend",
                signals=[fw],
            )

        if "vue" in deps:
            return AdapterDetection(
                adapter_name=self.name,
                language=lang,
                framework="vue",
                template="react-vite",
                confidence="high",
                confidence_score=0.93,
                root_dir=root,
                dependency_files=dep_files,
                package_manager=pm,
                runtime_version="22",
                install_command=install_cmd,
                build_command=f"{pm} run build",
                build_output="dist",
                start_command="nginx (serves dist/)",
                internal_port=80,
                service_role="frontend",
                signals=["vue in package.json"],
            )

        has_vite_cfg = any(n.startswith("vite.config.") for n in files)
        if "react" in deps and ("vite" in deps or has_vite_cfg):
            return AdapterDetection(
                adapter_name=self.name,
                language=lang,
                framework="react-vite",
                template="react-vite",
                confidence="high",
                confidence_score=0.95,
                root_dir=root,
                dependency_files=dep_files,
                package_manager=pm,
                runtime_version="22",
                install_command=install_cmd,
                build_command=f"{pm} run build",
                build_output="dist",
                start_command="nginx (serves dist/)",
                internal_port=80,
                health_endpoint="/",
                service_role="frontend",
                signals=["react + vite"],
            )

        if "react" in deps or "react-scripts" in deps:
            return AdapterDetection(
                adapter_name=self.name,
                language=lang,
                framework="react",
                template="react-vite",
                confidence="high",
                confidence_score=0.90,
                root_dir=root,
                dependency_files=dep_files,
                package_manager=pm,
                runtime_version="22",
                install_command=install_cmd,
                build_command=f"{pm} run build",
                build_output="build" if "react-scripts" in deps else "dist",
                start_command="nginx (serves dist/)",
                internal_port=80,
                health_endpoint="/",
                service_role="frontend",
                signals=["react"],
            )

        if "vite" in deps or has_vite_cfg:
            return AdapterDetection(
                adapter_name=self.name,
                language=lang,
                framework="vite",
                template="react-vite",
                confidence="high",
                confidence_score=0.90,
                root_dir=root,
                dependency_files=dep_files,
                package_manager=pm,
                runtime_version="22",
                install_command=install_cmd,
                build_command=f"{pm} run build",
                build_output="dist",
                start_command="nginx (serves dist/)",
                internal_port=80,
                health_endpoint="/",
                service_role="frontend",
                signals=["vite"],
            )

        # Backend Node.js / Express / Bun / TypeScript
        main = pkg.get("main") or "index.js"
        if not isinstance(main, str) or not SAFE_JS_MAIN.match(main):
            main = "index.js"
        for cand in (main, "server.js", "index.js", "app.js", "app.ts", "src/index.js", "src/server.js"):
            if (root / cand).is_file():
                main = cand
                break

        fw = "bun" if pm == "bun" else ("express" if "express" in deps else "node")
        build_cmd = f"{pm} run build" if "build" in scripts else ""
        start_cmd = f"{pm} start" if "start" in scripts else f"node {main}"

        return AdapterDetection(
            adapter_name=self.name,
            language=lang,
            framework=fw,
            template="node-generic",
            confidence="high",
            confidence_score=0.90,
            root_dir=root,
            dependency_files=dep_files,
            package_manager=pm,
            runtime_version="22",
            install_command=install_cmd,
            build_command=build_cmd,
            start_command=start_cmd,
            entry_point=main,
            internal_port=8000,
            health_endpoint="/",
            service_role="fullstack" if (root / "frontend" / "package.json").is_file() else "backend",
            signals=["package.json", fw],
        )
