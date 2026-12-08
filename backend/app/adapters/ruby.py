"""Ruby framework adapter (Rails, Sinatra, Hanami)."""
from __future__ import annotations

from pathlib import Path

from app.adapters.base import AdapterDetection, BaseFrameworkAdapter


class RubyAdapter(BaseFrameworkAdapter):
    name = "ruby"
    language = "ruby"

    def detect(self, root: Path) -> AdapterDetection | None:
        if not root.is_dir():
            return None

        gemfile = root / "Gemfile"
        if not gemfile.is_file():
            return None

        txt = gemfile.read_text(encoding="utf-8", errors="ignore").lower()
        fw = "rails" if ("rails" in txt or (root / "config.ru").is_file() and (root / "bin" / "rails").is_file()) else (
            "sinatra" if "sinatra" in txt else (
                "hanami" if "hanami" in txt else "ruby"
            )
        )
        dep_files = [f for f in ("Gemfile", "Gemfile.lock") if (root / f).is_file()]
        start_cmd = "bundle exec rails server -b 0.0.0.0 -p 8000" if fw == "rails" else "bundle exec rackup -o 0.0.0.0 -p 8000"

        return AdapterDetection(
            adapter_name=self.name,
            language="ruby",
            framework=fw,
            template="node-generic",
            confidence="high",
            confidence_score=0.94,
            root_dir=root,
            dependency_files=dep_files,
            package_manager="bundler",
            runtime_version="3.3",
            install_command="bundle install",
            build_command="bundle exec rails assets:precompile" if fw == "rails" else "",
            start_command=start_cmd,
            entry_point="config.ru" if (root / "config.ru").is_file() else "Gemfile",
            internal_port=8000,
            health_endpoint="/",
            signals=["Gemfile", fw],
        )
