"""Adapters for C/C++, R, Elixir, Scala, Dart, and Static HTML/CSS/JS."""
from __future__ import annotations

from pathlib import Path

from app.adapters.base import AdapterDetection, BaseFrameworkAdapter


class ElixirAdapter(BaseFrameworkAdapter):
    name = "elixir"
    language = "elixir"

    def detect(self, root: Path) -> AdapterDetection | None:
        if not (root / "mix.exs").is_file():
            return None
        txt = (root / "mix.exs").read_text(encoding="utf-8", errors="ignore").lower()
        fw = "phoenix" if "phoenix" in txt else "elixir"
        return AdapterDetection(
            adapter_name=self.name,
            language="elixir",
            framework=fw,
            template="node-generic",
            confidence="high",
            confidence_score=0.92,
            root_dir=root,
            dependency_files=["mix.exs"],
            package_manager="mix",
            install_command="mix deps.get",
            build_command="mix compile",
            start_command="mix phx.server" if fw == "phoenix" else "mix run --no-halt",
            entry_point="mix.exs",
            internal_port=4000,
            signals=["mix.exs", fw],
        )


class ScalaAdapter(BaseFrameworkAdapter):
    name = "scala"
    language = "scala"

    def detect(self, root: Path) -> AdapterDetection | None:
        if not (root / "build.sbt").is_file():
            return None
        txt = (root / "build.sbt").read_text(encoding="utf-8", errors="ignore").lower()
        fw = "play" if "play" in txt else "scala"
        return AdapterDetection(
            adapter_name=self.name,
            language="scala",
            framework=fw,
            template="node-generic",
            confidence="high",
            confidence_score=0.90,
            root_dir=root,
            dependency_files=["build.sbt"],
            package_manager="sbt",
            install_command="sbt update",
            build_command="sbt stage",
            start_command="sbt run",
            entry_point="build.sbt",
            internal_port=9000,
            signals=["build.sbt", fw],
        )


class DartAdapter(BaseFrameworkAdapter):
    name = "dart"
    language = "dart"

    def detect(self, root: Path) -> AdapterDetection | None:
        if not (root / "pubspec.yaml").is_file():
            return None
        return AdapterDetection(
            adapter_name=self.name,
            language="dart",
            framework="dart",
            template="node-generic",
            confidence="high",
            confidence_score=0.88,
            root_dir=root,
            dependency_files=["pubspec.yaml"],
            package_manager="pub",
            install_command="dart pub get",
            build_command="dart compile exe bin/server.dart -o server",
            start_command="./server",
            entry_point="bin/server.dart",
            internal_port=8080,
            signals=["pubspec.yaml"],
        )


class RAdapter(BaseFrameworkAdapter):
    name = "r"
    language = "r"

    def detect(self, root: Path) -> AdapterDetection | None:
        files = {p.name for p in root.iterdir()} if root.is_dir() else set()
        if not any(f in files for f in ("app.R", "server.R", "plumber.R")):
            return None
        fw = "shiny" if ("app.R" in files or "server.R" in files) else "plumber"
        entry = "app.R" if "app.R" in files else ("plumber.R" if "plumber.R" in files else "server.R")
        return AdapterDetection(
            adapter_name=self.name,
            language="r",
            framework=fw,
            template="node-generic",
            confidence="high",
            confidence_score=0.88,
            root_dir=root,
            dependency_files=[f for f in ("DESCRIPTION", "renv.lock") if f in files],
            package_manager="cran",
            start_command=f"Rscript {entry}",
            entry_point=entry,
            internal_port=8000,
            signals=[entry, fw],
        )


class CppAdapter(BaseFrameworkAdapter):
    name = "cpp"
    language = "c/c++"

    def detect(self, root: Path) -> AdapterDetection | None:
        files = {p.name for p in root.iterdir()} if root.is_dir() else set()
        has_cmake = "CMakeLists.txt" in files
        has_make = "Makefile" in files
        c_files = [f for f in files if f.endswith((".c", ".cpp", ".cc", ".cxx"))]
        if not has_cmake and not has_make and not c_files:
            return None
        lang = "cpp" if any(f.endswith((".cpp", ".cc", ".cxx")) for f in c_files) else "c"
        build_cmd = "cmake -B build && cmake --build build" if has_cmake else (
            "make" if has_make else f"g++ -O2 {c_files[0]} -o app"
        )
        return AdapterDetection(
            adapter_name=self.name,
            language=lang,
            framework=lang,
            template="node-generic",
            confidence="medium",
            confidence_score=0.75,
            root_dir=root,
            dependency_files=[f for f in ("CMakeLists.txt", "Makefile") if f in files],
            build_command=build_cmd,
            start_command="./build/app" if has_cmake else "./app",
            entry_point=c_files[0] if c_files else "Makefile",
            internal_port=8080,
            signals=["CMakeLists.txt" if has_cmake else ("Makefile" if has_make else c_files[0])],
        )


class StaticHtmlAdapter(BaseFrameworkAdapter):
    name = "static"
    language = "html"

    def detect(self, root: Path) -> AdapterDetection | None:
        if not root.is_dir():
            return None
        files = {p.name for p in root.iterdir()}
        if "index.html" in files or any(root.glob("*.html")):
            return AdapterDetection(
                adapter_name=self.name,
                language="html",
                framework="static",
                template="static",
                confidence="high",
                confidence_score=0.82,
                root_dir=root,
                dependency_files=[],
                build_command="",
                start_command="nginx (serves html)",
                entry_point="index.html" if "index.html" in files else next(p.name for p in root.glob("*.html")),
                internal_port=80,
                health_endpoint="/",
                service_role="static",
                signals=["index.html"],
            )
        return None
