"""Java & JVM buildpack — Spring Boot, Quarkus, Maven, Gradle."""
from __future__ import annotations

import re
from pathlib import Path
from app.buildpacks.base import BuildPlan, Buildpack, DetectionResult


class JavaBuildpack(Buildpack):
    name: str = "java"

    def detect(self, path: Path) -> DetectionResult | None:
        p = Path(path)
        is_maven = (p / "pom.xml").is_file()
        is_gradle = (p / "build.gradle").is_file() or (p / "build.gradle.kts").is_file()

        if not is_maven and not is_gradle:
            return None

        framework = "gradle" if is_gradle else "maven"
        signals = []
        confidence = 88
        port = 8080
        required_services = []

        content = ""
        manifest = "pom.xml" if is_maven else ("build.gradle.kts" if (p / "build.gradle.kts").is_file() else "build.gradle")
        try:
            content = (p / manifest).read_text(encoding="utf-8", errors="ignore").lower()
        except Exception:
            pass

        if "spring-boot" in content or "org.springframework.boot" in content:
            framework = "spring-boot"
            confidence = 95
            signals.append("Spring Boot detected")
        elif "quarkus" in content or "io.quarkus" in content:
            framework = "quarkus"
            confidence = 95
            signals.append("Quarkus detected")

        if "postgresql" in content or "postgres" in content:
            required_services.append("postgres")
        if "mysql" in content or "mariadb" in content:
            required_services.append("mysql")
        if "redis" in content:
            required_services.append("redis")
        if "mongodb" in content or "mongo" in content:
            required_services.append("mongo")

        tool = "maven" if is_maven else "gradle"
        language = "java"
        if (p / "build.gradle.kts").is_file() and "kotlin" in content:
            language = "kotlin"
        elif list(p.glob("*.kt")) or list(p.glob("**/*.kt")):
            language = "kotlin"
        signals.append(f"Build tool: {tool}")

        return DetectionResult(
            buildpack_name=self.name,
            language=language,
            framework=framework,
            confidence=confidence,
            service_role="backend",
            dependency_files=[manifest],
            package_manager=tool,
            runtime_version="17",
            signals=signals,
            metadata={"tool": tool, "framework": framework, "port": port, "required_services": required_services, "language": language},
        )

    def plan(self, path: Path, detection: DetectionResult) -> BuildPlan:
        tool = detection.metadata.get("tool", "maven")
        framework = detection.metadata.get("framework", "spring-boot")
        port = detection.metadata.get("port", 8080)
        required_services = detection.metadata.get("required_services", [])

        if tool == "maven":
            install_cmd = "mvn dependency:go-offline"
            build_cmd = "mvn clean package -DskipTests"
            test_cmd = "mvn test"
        else:
            install_cmd = "./gradlew dependencies || gradle dependencies"
            build_cmd = "./gradlew build -x test || gradle build -x test"
            test_cmd = "./gradlew test || gradle test"

        start_cmd = "java -jar target/*.jar" if tool == "maven" else "java -jar build/libs/*.jar"

        return BuildPlan(
            language=detection.language,
            framework=framework,
            runtime_image="eclipse-temurin:17-jre-alpine",
            install_command=install_cmd,
            build_command=build_cmd,
            test_command=test_cmd,
            start_command=start_cmd,
            internal_port=port,
            health_path="/actuator/health" if framework == "spring-boot" else "/",
            required_services=required_services,
            env_vars={"PORT": str(port), "SERVER_PORT": str(port)},
            notes=[f"Java application built with {tool} targeting JRE 17."],
            status="supported",
            buildpack=self.name,
            service_role="backend",
            signals=detection.signals,
        )
