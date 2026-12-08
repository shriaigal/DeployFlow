"""Comprehensive verification tests across all framework test fixtures."""
from __future__ import annotations

from pathlib import Path
import pytest

from app.buildpacks.registry import BuildpackRegistry
from app.services.analyzer import analyze
from app.services.dockerfile_generator import generate_dockerfile

FIXTURES_DIR = Path(__file__).parent / "fixtures"


@pytest.fixture
def registry():
    return BuildpackRegistry()


def test_flask_fixture(registry):
    path = FIXTURES_DIR / "flask"
    plan = registry.detect_and_plan(path)
    assert plan.status == "supported"
    assert plan.language == "python"
    assert plan.framework == "flask"
    assert plan.internal_port == 8000
    dockerfile = generate_dockerfile(plan, path)
    assert "FROM python:3.12-slim" in dockerfile


def test_fastapi_fixture(registry):
    path = FIXTURES_DIR / "fastapi"
    plan = registry.detect_and_plan(path)
    assert plan.status == "supported"
    assert plan.language == "python"
    assert plan.framework == "fastapi"
    assert "uvicorn" in plan.start_command


def test_django_fixture(registry):
    path = FIXTURES_DIR / "django"
    plan = registry.detect_and_plan(path)
    assert plan.status == "supported"
    assert plan.language == "python"
    assert plan.framework == "django"
    assert "manage.py runserver" in plan.start_command


def test_express_fixture(registry):
    path = FIXTURES_DIR / "express"
    plan = registry.detect_and_plan(path)
    assert plan.status == "supported"
    assert plan.language == "javascript"
    assert plan.framework == "express"
    assert plan.service_role == "backend"


def test_nextjs_fixture(registry):
    path = FIXTURES_DIR / "nextjs"
    plan = registry.detect_and_plan(path)
    assert plan.status == "supported"
    assert plan.language == "javascript"
    assert plan.framework == "nextjs"


def test_vite_react_fixture(registry):
    path = FIXTURES_DIR / "vite-react"
    plan = registry.detect_and_plan(path)
    assert plan.status == "supported"
    assert plan.language == "javascript"
    assert plan.framework == "react-vite"
    assert plan.service_role == "frontend"
    assert plan.internal_port == 80
    dockerfile = generate_dockerfile(plan, path)
    assert "FROM nginx:1.27-alpine" in dockerfile


def test_angular_fixture(registry):
    path = FIXTURES_DIR / "angular"
    plan = registry.detect_and_plan(path)
    assert plan.status == "supported"
    assert plan.language == "javascript"
    assert plan.framework == "angular"
    assert plan.service_role == "frontend"


def test_static_html_fixture(registry):
    path = FIXTURES_DIR / "static-html"
    plan = registry.detect_and_plan(path)
    assert plan.status == "supported"
    assert plan.language == "html"
    assert plan.framework == "static"
    assert plan.service_role == "static"
    assert plan.internal_port == 80


def test_java_maven_fixture(registry):
    path = FIXTURES_DIR / "java-maven"
    plan = registry.detect_and_plan(path)
    assert plan.status == "supported"
    assert plan.language == "java"
    assert plan.framework == "spring-boot"
    assert plan.internal_port == 8080


def test_java_gradle_fixture(registry):
    path = FIXTURES_DIR / "java-gradle"
    plan = registry.detect_and_plan(path)
    assert plan.status == "supported"
    assert plan.language == "java"
    assert plan.framework == "gradle"


def test_golang_fixture(registry):
    path = FIXTURES_DIR / "golang"
    plan = registry.detect_and_plan(path)
    assert plan.status == "supported"
    assert plan.language == "go"
    assert plan.framework == "gin"


def test_php_laravel_fixture(registry):
    path = FIXTURES_DIR / "php-laravel"
    plan = registry.detect_and_plan(path)
    assert plan.status == "supported"
    assert plan.language == "php"
    assert plan.framework == "laravel"


def test_ruby_rails_fixture(registry):
    path = FIXTURES_DIR / "ruby-rails"
    plan = registry.detect_and_plan(path)
    assert plan.status == "supported"
    assert plan.language == "ruby"
    assert plan.framework == "rails"


def test_dotnet_fixture(registry):
    path = FIXTURES_DIR / "dotnet"
    plan = registry.detect_and_plan(path)
    assert plan.status == "supported"
    assert plan.language == "csharp"
    assert plan.framework == "aspnet-core"


def test_rust_fixture(registry):
    path = FIXTURES_DIR / "rust"
    plan = registry.detect_and_plan(path)
    assert plan.status == "supported"
    assert plan.language == "rust"
    assert plan.framework == "axum"


def test_custom_dockerfile_fixture(registry):
    path = FIXTURES_DIR / "custom-dockerfile"
    plan = registry.detect_and_plan(path)
    assert plan.status == "supported"
    assert plan.language == "docker"
    assert plan.framework == "dockerfile"
    assert plan.internal_port == 9090
    dockerfile = generate_dockerfile(plan, path)
    assert "FROM alpine:3.20" in dockerfile
    assert "EXPOSE 9090" in dockerfile


def test_docker_compose_fixture(registry):
    path = FIXTURES_DIR / "docker-compose"
    plan = registry.detect_and_plan(path)
    assert plan.status == "supported"
    assert plan.language == "docker"
    assert plan.framework == "compose"
    assert "postgres" in plan.required_services


def test_monorepo_fixture(registry):
    path = FIXTURES_DIR / "monorepo"
    plan = registry.detect_and_plan(path)
    assert plan.status == "supported"
    assert plan.language == "multiple"
    assert plan.framework == "monorepo"
    assert len(plan.components) == 2


def test_unsupported_fixture_cleanly_rejected(registry):
    path = FIXTURES_DIR / "unsupported"
    plan = registry.detect_and_plan(path)
    # MUST NOT report as python-flask auto-scaffold!
    assert plan.status == "unsupported"
    assert plan.language == "unsupported"
    assert plan.framework == "unsupported"
    assert plan.unsupported_reason is not None
    assert "No supported application manifest" in plan.unsupported_reason
