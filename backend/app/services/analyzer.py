"""Static source analysis. Reads files only; never executes repository code or scripts.
Build/start commands come from reviewed templates, not from the repository."""
import json
import re
from pathlib import Path

SKIP_DIRS = {"node_modules", ".git", "venv", ".venv", "__pycache__", "dist", "build", "target", "__MACOSX"}
MAX_FILE_BYTES = 512 * 1024
MAX_PY_FILES = 400
SAFE_JS_MAIN = re.compile(r"^[\w./-]+\.(?:js|mjs|cjs)$")

TEMPLATES = {
    "python-fastapi": ("pip install -r requirements.txt", "uvicorn {target} --host 0.0.0.0 --port 8000", 8000),
    "python-flask": ("pip install -r requirements.txt", "gunicorn -b 0.0.0.0:8000 {target}", 8000),
    "python-django": ("pip install -r requirements.txt", "gunicorn -b 0.0.0.0:8000 {target}", 8000),
    "react-vite": ("npm ci && npm run build", "nginx (serves dist/)", 80),
    "node-generic": ("npm ci", "{target}", 3000),
    "java-maven": ("mvn -B -DskipTests package", "java -jar target/*.jar", 8080),
    "java-gradle": ("gradle build -x test --no-daemon", "java -jar build/libs/*.jar", 8080),
}


def _read(p: Path) -> str:
    try:
        return p.read_text(errors="ignore")[:MAX_FILE_BYTES]
    except OSError:
        return ""


def find_project_root(path: Path) -> Path:
    children = [c for c in path.iterdir() if c.name not in SKIP_DIRS]
    if len(children) == 1 and children[0].is_dir():
        return children[0]
    return path


def _py_files(root: Path):
    n = 0
    for p in sorted(root.rglob("*.py")):
        if any(part in SKIP_DIRS for part in p.relative_to(root).parts):
            continue
        yield p
        n += 1
        if n >= MAX_PY_FILES:
            return


def _dotted(root: Path, p: Path) -> str:
    return ".".join(p.relative_to(root).with_suffix("").parts)


def _find_py_app(root: Path, ctor: str):
    pat = re.compile(rf"^(\w+)\s*(?::[^=]+)?=\s*{ctor}\(", re.M)
    for p in _py_files(root):
        m = pat.search(_read(p))
        if m:
            return f"{_dotted(root, p)}:{m.group(1)}"
    return None


def _result(template, language, framework, confidence, root, deps, target=None, notes=None, components=None):
    build, start, port = TEMPLATES[template]
    return {"template": template, "language": language, "framework": framework, "confidence": confidence,
            "dependency_files": deps, "entry_point": target, "build_command": build,
            "start_command": start.format(target=target or "?"), "port": port,
            "components": components or [{"role": "backend", "framework": framework}],
            "notes": notes or [], "root": str(root.name)}

def analyze(path: Path) -> dict:
    root = find_project_root(Path(path))

    # --- Monorepo detection
    if root.is_dir():
        components = []

        for folder, role in (
            ("frontend", "frontend"),
            ("backend", "backend"),
        ):
            component_path = root / folder

            if component_path.is_dir():
                result = analyze(component_path)

                if result.get("confidence") in {"high", "medium"}:
                    components.append({
                        "role": role,
                        "path": folder,
                        "framework": result.get("framework"),
                        "language": result.get("language"),
                        "confidence": result.get("confidence"),
                        "build_command": result.get("build_command"),
                        "start_command": result.get("start_command"),
                        "port": result.get("port"),
                        "dependency_files": result.get("dependency_files", []),
                        "entry_point": result.get("entry_point"),
                    })

        if len(components) >= 2:
            return {
                "template": "monorepo",
                "language": "multiple",
                "framework": "multi-service",
                "confidence": "high",
                "dependency_files": [],
                "entry_point": None,
                "build_command": None,
                "start_command": None,
                "port": None,
                "components": components,
                "notes": ["Multiple application components detected."],
                "root": root.name,
            }

    files = {p.name for p in root.iterdir()} if root.exists() else set()
    deps_found = sorted(n for n in files if n in {"requirements.txt", "pyproject.toml", "package.json", "pom.xml",
                                                   "build.gradle", "build.gradle.kts", "Pipfile"})
    py_text = (_read(root / "requirements.txt") + _read(root / "pyproject.toml") + _read(root / "Pipfile")).lower()

    # --- Python
    if "manage.py" in files and "django" in py_text:
        m = re.search(r"DJANGO_SETTINGS_MODULE['\"]?\s*,\s*['\"]([\w.]+)\.settings", _read(root / "manage.py"))
        target = f"{m.group(1)}.wsgi:application" if m else None
        return _result("python-django", "python", "django", "high" if target else "low", root, deps_found, target,
                       [] if target else ["Could not determine Django project module"])
    if "fastapi" in py_text:
        target = _find_py_app(root, "FastAPI")
        return _result("python-fastapi", "python", "fastapi", "high" if target else "low", root, deps_found, target,
                       [] if target else ["FastAPI app object not found; specify module:app"])
    if "flask" in py_text:
        target = _find_py_app(root, "Flask")
        return _result("python-flask", "python", "flask", "high" if target else "low", root, deps_found, target,
                       [] if target else ["Flask app object not found; specify module:app"])

    # --- JavaScript
    if "package.json" in files:
        try:
            pkg = json.loads(_read(root / "package.json"))
        except json.JSONDecodeError:
            return {"template": None, "language": "javascript", "framework": None, "confidence": "low",
                    "dependency_files": deps_found, "notes": ["package.json is not valid JSON"]}
        deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
        has_vite_cfg = any(n.startswith("vite.config.") for n in files)
        if "react" in deps and ("vite" in deps or has_vite_cfg):
            return _result("react-vite", "javascript", "react-vite", "high", root, deps_found, None,
                           components=[{"role": "frontend", "framework": "react-vite"}])
        main = pkg.get("main") or "index.js"
        scripts = pkg.get("scripts", {})
        if isinstance(main, str) and SAFE_JS_MAIN.match(main) and ("start" in scripts or (root / main).exists()):
            return _result("node-generic", "javascript", "node", "high" if (root / main).exists() else "medium",
                           root, deps_found, f"node {main}")
        return {"template": None, "language": "javascript", "framework": "node", "confidence": "low",
                "dependency_files": deps_found, "notes": ["Could not determine a safe Node entry point"]}

    # --- Java
    if "pom.xml" in files:
        return _result("java-maven", "java", "maven", "high", root, deps_found)
    if "build.gradle" in files or "build.gradle.kts" in files:
        return _result("java-gradle", "java", "gradle", "high", root, deps_found)

    return {"template": None, "language": None, "framework": None, "confidence": "low",
            "dependency_files": deps_found, "notes": ["No supported project type detected; manual configuration required"]}
