"""Ruby buildpack — Rails, Sinatra, Puma."""
from __future__ import annotations

from pathlib import Path
from app.buildpacks.base import BuildPlan, Buildpack, DetectionResult


class RubyBuildpack(Buildpack):
    name: str = "ruby"

    def detect(self, path: Path) -> DetectionResult | None:
        p = Path(path)
        gemfile = p / "Gemfile"
        if not gemfile.is_file():
            return None

        framework = "ruby-generic"
        signals = ["Found Gemfile"]
        confidence = 88
        port = 3000
        required_services = []

        try:
            content = gemfile.read_text(encoding="utf-8", errors="ignore").lower()
            if "rails" in content or (p / "bin" / "rails").is_file():
                framework = "rails"
                confidence = 95
                signals.append("Ruby on Rails detected")
            elif "sinatra" in content:
                framework = "sinatra"
                confidence = 90
                signals.append("Sinatra detected")
                port = 4567

            if "pg" in content or "postgres" in content:
                required_services.append("postgres")
            if "mysql2" in content:
                required_services.append("mysql")
            if "redis" in content:
                required_services.append("redis")
        except Exception:
            pass

        return DetectionResult(
            buildpack_name=self.name,
            language="ruby",
            framework=framework,
            confidence=confidence,
            service_role="backend",
            dependency_files=["Gemfile"],
            package_manager="bundler",
            runtime_version="3.2",
            signals=signals,
            metadata={"framework": framework, "port": port, "required_services": required_services},
        )

    def plan(self, path: Path, detection: DetectionResult) -> BuildPlan:
        framework = detection.metadata.get("framework", "rails")
        port = detection.metadata.get("port", 3000)
        required_services = detection.metadata.get("required_services", [])

        if framework == "rails":
            install_cmd = "bundle install --jobs 4 --retry 3"
            build_cmd = "bundle exec rake assets:precompile RAILS_ENV=production"
            test_cmd = "bundle exec rake test"
            start_cmd = f"bundle exec rails server -b 0.0.0.0 -p {port} -e production"
        else:
            install_cmd = "bundle install"
            build_cmd = ""
            test_cmd = "bundle exec rake test"
            start_cmd = f"bundle exec ruby app.rb -p {port} -o 0.0.0.0"

        return BuildPlan(
            language="ruby",
            framework=framework,
            runtime_image="ruby:3.2-slim",
            install_command=install_cmd,
            build_command=build_cmd,
            test_command=test_cmd,
            start_command=start_cmd,
            internal_port=port,
            health_path="/",
            required_services=required_services,
            env_vars={"PORT": str(port), "RAILS_ENV": "production"},
            notes=[f"Ruby application ({framework})."],
            status="supported",
            buildpack=self.name,
            service_role="backend",
            signals=detection.signals,
        )
