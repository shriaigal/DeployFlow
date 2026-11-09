
import json
import os
import shutil
from pathlib import Path


def main():
    source = Path("/input").resolve()
    workspace = Path("/workspace").resolve()
    destination = workspace / "source"

    if not source.is_dir():
        raise RuntimeError("Deployment source is unavailable")

    if destination.exists():
        raise RuntimeError("Workspace already contains source")

    # Reject symbolic links before copying untrusted files.
    for item in source.rglob("*"):
        if item.is_symlink():
            raise RuntimeError("Symbolic links are not allowed")

    shutil.copytree(source, destination)

    result = {
        "status": "source_staged",
        "uid": os.getuid(),
        "source": str(source),
        "workspace": str(destination),
        "components": sorted(
            item.name
            for item in destination.iterdir()
            if item.is_dir()
        ),
        "frontend_package": (
            (destination / "frontend" / "package.json").is_file()
        ),
        "backend_requirements": (
            (destination / "backend" / "requirements.txt").is_file()
        ),
    }

    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
