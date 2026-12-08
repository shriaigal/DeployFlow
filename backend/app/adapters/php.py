"""PHP framework adapter (Laravel, Symfony, CodeIgniter, WordPress, Generic PHP)."""
from __future__ import annotations

from pathlib import Path

from app.adapters.base import AdapterDetection, BaseFrameworkAdapter


def _read(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8", errors="ignore")[:131072]
    except OSError:
        return ""


class PhpAdapter(BaseFrameworkAdapter):
    name = "php"
    language = "php"

    def detect(self, root: Path) -> AdapterDetection | None:
        if not root.is_dir():
            return None

        files = {p.name for p in root.iterdir()}
        has_composer = "composer.json" in files
        has_index_php = "index.php" in files or (root / "public" / "index.php").is_file()

        if not has_composer and not has_index_php:
            return None

        composer_txt = _read(root / "composer.json").lower()
        dep_files = [f for f in ("composer.json", "composer.lock") if f in files]

        fw = "php"
        doc_root = "public" if (root / "public" / "index.php").is_file() else "."
        if "artisan" in files or "laravel/framework" in composer_txt:
            fw = "laravel"
        elif "symfony/framework-bundle" in composer_txt:
            fw = "symfony"
        elif "codeigniter" in composer_txt:
            fw = "codeigniter"
        elif "wp-config.php" in files or "wp-content" in files:
            fw = "wordpress"

        return AdapterDetection(
            adapter_name=self.name,
            language="php",
            framework=fw,
            template="node-generic",
            confidence="high",
            confidence_score=0.93 if has_composer else 0.80,
            root_dir=root,
            dependency_files=dep_files,
            package_manager="composer" if has_composer else None,
            runtime_version="8.3",
            install_command="composer install --no-dev --optimize-autoloader" if has_composer else "",
            build_command="",
            start_command=f"php -S 0.0.0.0:8000 -t {doc_root}",
            entry_point=f"{doc_root}/index.php",
            internal_port=8000,
            health_endpoint="/",
            signals=["composer.json" if has_composer else "index.php", fw],
        )
