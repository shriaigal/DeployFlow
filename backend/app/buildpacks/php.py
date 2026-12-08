"""PHP buildpack — Composer, Laravel, Symfony, php-fpm."""
from __future__ import annotations

import json
from pathlib import Path
from app.buildpacks.base import BuildPlan, Buildpack, DetectionResult


class PhpBuildpack(Buildpack):
    name: str = "php"

    def detect(self, path: Path) -> DetectionResult | None:
        p = Path(path)
        comp_file = p / "composer.json"
        is_flat_php = any(p.glob("*.php"))

        if not comp_file.is_file() and not is_flat_php:
            return None

        framework = "php-generic"
        signals = []
        confidence = 85
        port = 8000
        required_services = []

        if comp_file.is_file():
            signals.append("composer.json detected")
            try:
                data = json.loads(comp_file.read_text(encoding="utf-8", errors="ignore"))
                req = {**data.get("require", {}), **data.get("require-dev", {})}
                if "laravel/framework" in req or (p / "artisan").is_file():
                    framework = "laravel"
                    confidence = 95
                    signals.append("Laravel detected")
                elif "symfony/framework-bundle" in req:
                    framework = "symfony"
                    confidence = 95
                    signals.append("Symfony detected")

                deps_str = " ".join(req.keys()).lower()
                if "postgres" in deps_str or "pgsql" in deps_str:
                    required_services.append("postgres")
                if "mysql" in deps_str:
                    required_services.append("mysql")
                if "redis" in deps_str or "predis" in deps_str:
                    required_services.append("redis")
                if "mongodb" in deps_str:
                    required_services.append("mongo")
            except Exception:
                pass
        else:
            signals.append("Flat PHP script detected")

        return DetectionResult(
            buildpack_name=self.name,
            language="php",
            framework=framework,
            confidence=confidence,
            service_role="backend",
            dependency_files=["composer.json"] if comp_file.is_file() else ["index.php"],
            package_manager="composer" if comp_file.is_file() else None,
            signals=signals,
            metadata={"framework": framework, "port": port, "required_services": required_services},
        )

    def plan(self, path: Path, detection: DetectionResult) -> BuildPlan:
        framework = detection.metadata.get("framework", "php-generic")
        port = detection.metadata.get("port", 8000)
        required_services = detection.metadata.get("required_services", [])
        p = Path(path)

        if framework == "laravel":
            install_cmd = "composer install --no-dev --optimize-autoloader"
            build_cmd = "php artisan config:cache && php artisan route:cache"
            test_cmd = "php artisan test"
            start_cmd = f"php artisan serve --host=0.0.0.0 --port={port}"
        elif (p / "composer.json").is_file():
            install_cmd = "composer install --no-dev --optimize-autoloader"
            build_cmd = ""
            test_cmd = "composer test"
            start_cmd = f"php -S 0.0.0.0:{port} -t public index.php" if (p / "public").is_dir() else f"php -S 0.0.0.0:{port}"
        else:
            install_cmd = ""
            build_cmd = ""
            test_cmd = ""
            start_cmd = f"php -S 0.0.0.0:{port}"

        return BuildPlan(
            language="php",
            framework=framework,
            runtime_image="php:8.2-cli-alpine",
            install_command=install_cmd,
            build_command=build_cmd,
            test_command=test_cmd,
            start_command=start_cmd,
            internal_port=port,
            health_path="/",
            required_services=required_services,
            env_vars={"PORT": str(port)},
            notes=[f"PHP application ({framework})."],
            status="supported",
            buildpack=self.name,
            service_role="backend",
            signals=detection.signals,
        )
