"""Static source analysis using the plugin-based Buildpack system.
Reads files only; never executes repository code or scripts."""
from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any

from app.buildpacks.registry import BuildpackRegistry, unnest_project_root


def analyze(path: Path) -> dict[str, Any]:
    """Analyze a project directory using the Buildpack registry and return a BuildPlan dictionary."""
    root = unnest_project_root(Path(path))

    # Check for unsafe main in package.json
    pkg_file = root / "package.json"
    if pkg_file.is_file():
        try:
            pkg_data = json.loads(pkg_file.read_text(encoding="utf-8", errors="ignore"))
            main_field = str(pkg_data.get("main", ""))
            if any(char in main_field for char in (";", "|", "&", ">", "`", "$")):
                return {
                    "template": None,
                    "confidence": "low",
                    "status": "unsupported",
                    "framework": "unsupported",
                    "language": "javascript",
                    "unsupported_reason": "Unsafe command injection detected in package.json main field",
                    "build_plan": None,
                    "components": [],
                }
        except Exception:
            pass

    plan = BuildpackRegistry().detect_and_plan(root)
    plan_dict = plan.to_dict()

    confidence = "low" if plan.status == "unsupported" else "high"
    template = None if plan.status == "unsupported" else plan.framework

    if plan.language == "java":
        if plan.framework == "maven":
            template = "java-maven"
        elif plan.framework == "gradle":
            template = "java-gradle"

    # Compute clean framework entry point
    entry_point = plan.start_command
    if plan.framework == "fastapi":
        if (root / "app" / "main.py").is_file():
            entry_point = "app.main:app"
        elif (root / "server.py").is_file():
            entry_point = "server:app"
        elif (root / "main.py").is_file():
            entry_point = "main:app"
        else:
            entry_point = "app:app"
    elif plan.framework == "flask":
        if (root / "server.py").is_file():
            entry_point = "server:app"
        elif (root / "wsgi.py").is_file():
            entry_point = "wsgi:app"
        else:
            entry_point = "app:app"
    elif plan.framework == "django":
        entry_point = "core.wsgi:application"
        if (root / "manage.py").is_file():
            try:
                content = (root / "manage.py").read_text(encoding="utf-8", errors="ignore")
                m = re.search(r"DJANGO_SETTINGS_MODULE['\"]\s*,\s*['\"]([^'\"]+)['\"]", content)
                if m:
                    mod = m.group(1).split(".")[0]
                    entry_point = f"{mod}.wsgi:application"
            except Exception:
                pass
    elif plan.framework in ("express", "node", "node-generic"):
        if (root / "server.js").is_file():
            entry_point = "server.js"
        elif (root / "index.js").is_file():
            entry_point = "index.js"
        elif (root / "app.js").is_file():
            entry_point = "app.js"

    framework_name = plan.framework
    if framework_name in ("node-express", "node-generic"):
        if not (root / "package.json").is_file() or "express" not in (root / "package.json").read_text(encoding="utf-8", errors="ignore"):
            framework_name = "node"

    # Provide backwards-compatible fields alongside the canonical build_plan
    plan_dict.update({
        "template": template,
        "framework": framework_name,
        "confidence": confidence,
        "confidence_score": 0.95 if confidence == "high" else 0.2,
        "port": plan.internal_port,
        "entry_point": entry_point,
        "start_command": f"uvicorn {entry_point} --host 0.0.0.0 --port 8000" if plan.framework == "fastapi" and entry_point else plan.start_command,
        "build_strategy": "dockerfile" if plan.framework == "dockerfile" else "compose" if plan.framework == "compose" else "buildpack",
        "root": root.name,
        "build_plan": plan.to_dict(),
        "components": plan.components or [],
    })
    return plan_dict
