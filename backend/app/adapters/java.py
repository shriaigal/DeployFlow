"""Java / JVM framework adapter (Spring Boot, Quarkus, Micronaut, Maven, Gradle, Kotlin)."""
from __future__ import annotations

from pathlib import Path

from app.adapters.base import AdapterDetection, BaseFrameworkAdapter


def _read(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8", errors="ignore")[:262144]
    except OSError:
        return ""


class JavaAdapter(BaseFrameworkAdapter):
    name = "java"
    language = "java"

    def detect(self, root: Path) -> AdapterDetection | None:
        if not root.is_dir():
            return None

        files = {p.name for p in root.iterdir()}
        has_pom = "pom.xml" in files
        has_gradle = "build.gradle" in files or "build.gradle.kts" in files
        if not has_pom and not has_gradle:
            return None

        manifest = _read(root / "pom.xml") if has_pom else (
            _read(root / "build.gradle.kts") if "build.gradle.kts" in files else _read(root / "build.gradle")
        )
        m_low = manifest.lower()

        is_kotlin = "kotlin" in m_low or "build.gradle.kts" in files or any(root.rglob("*.kt"))
        lang = "kotlin" if is_kotlin else "java"

        fw = "spring-boot" if "spring-boot" in m_low else (
            "quarkus" if "quarkus" in m_low else (
                "micronaut" if "micronaut" in m_low else ("maven" if has_pom else "gradle")
            )
        )

        if has_pom:
            build_cmd = "./mvnw -B -DskipTests package" if (root / "mvnw").is_file() else "mvn -B -DskipTests package"
            return AdapterDetection(
                adapter_name=self.name,
                language=lang,
                framework=fw,
                template="java-maven",
                confidence="high",
                confidence_score=0.96,
                root_dir=root,
                dependency_files=["pom.xml"],
                package_manager="maven",
                runtime_version="21",
                install_command="mvn -B dependency:resolve",
                build_command=build_cmd,
                build_output="target",
                start_command="java -jar target/*.jar",
                entry_point="target/*.jar",
                internal_port=8080,
                health_endpoint="/",
                signals=["pom.xml", fw],
            )

        dep_file = "build.gradle.kts" if "build.gradle.kts" in files else "build.gradle"
        build_cmd = "./gradlew build -x test --no-daemon" if (root / "gradlew").is_file() else "gradle build -x test --no-daemon"
        return AdapterDetection(
            adapter_name=self.name,
            language=lang,
            framework=fw,
            template="java-gradle",
            confidence="high",
            confidence_score=0.95,
            root_dir=root,
            dependency_files=[dep_file],
            package_manager="gradle",
            runtime_version="21",
            install_command=build_cmd,
            build_command=build_cmd,
            build_output="build/libs",
            start_command="java -jar build/libs/*.jar",
            entry_point="build/libs/*.jar",
            internal_port=8080,
            health_endpoint="/",
            signals=[dep_file, fw],
        )
