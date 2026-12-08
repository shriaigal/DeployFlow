import json
import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy import select

from app.models import (
    ApiEndpoint,
    Deployment,
    DeploymentEnvironment,
    DeploymentStage,
    HealthCheck,
    MonitoringMetric,
    Project,
)
from app.workers import monitoring_tasks, tasks
from tests.test_frontend_api import mkproject


# ---------------------------------------------------------------------------
# 1. Target Validation Tests
# ---------------------------------------------------------------------------

def test_validate_local_target_allows_valid_ports():
    assert monitoring_tasks.validate_local_target("http://localhost:9100") == "http://localhost:9100"
    assert monitoring_tasks.validate_local_target("http://127.0.0.1:8080") == "http://127.0.0.1:8080"
    assert monitoring_tasks.validate_local_target("http://deployflow-app-web-12345678:80") == "http://deployflow-app-web-12345678:80"


def test_validate_local_target_blocks_internal_ports():
    for blocked_port in (5432, 6379, 8765):
        with pytest.raises(ValueError, match="blocked for monitoring"):
            monitoring_tasks.validate_local_target(f"http://localhost:{blocked_port}")


def test_validate_target_dispatches_correctly(monkeypatch):
    # Local target uses validate_local_target
    assert monitoring_tasks.validate_target("http://localhost:9105") == "http://localhost:9105"

    # Non-local target uses validate_public_target
    monkeypatch.setattr(monitoring_tasks, "validate_public_target", lambda u: "https://example.com")
    assert monitoring_tasks.validate_target("https://example.com") == "https://example.com"


# ---------------------------------------------------------------------------
# 2. Endpoint Health Checking Tests
# ---------------------------------------------------------------------------

def test_check_endpoint_success(monkeypatch):
    endpoint = SimpleNamespace(
        id=uuid.uuid4(),
        project_id=uuid.uuid4(),
        method="GET",
        path="/health",
    )

    class FakeResponse:
        status_code = 200

    class FakeClient:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def request(self, method, url):
            assert method == "GET"
            assert url in ("http://localhost:9100/health", "http://host.docker.internal:9100/health")
            return FakeResponse()

    monkeypatch.setattr(monitoring_tasks.httpx, "Client", FakeClient)

    result = monitoring_tasks.check_endpoint("http://localhost:9100", endpoint)
    assert result.ok is True
    assert result.status_code == 200
    assert result.response_ms is not None
    assert result.error is None


def test_check_endpoint_http_error(monkeypatch):
    endpoint = SimpleNamespace(
        id=uuid.uuid4(),
        project_id=uuid.uuid4(),
        method="GET",
        path="/api/broken",
    )

    class FakeResponse:
        status_code = 500

    class FakeClient:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def request(self, method, url):
            return FakeResponse()

    monkeypatch.setattr(monitoring_tasks.httpx, "Client", FakeClient)

    result = monitoring_tasks.check_endpoint("http://localhost:9100", endpoint)
    assert result.ok is False
    assert result.status_code == 500
    assert "HTTP 500" in result.error


def test_check_endpoint_unavailable_application(monkeypatch):
    endpoint = SimpleNamespace(
        id=uuid.uuid4(),
        project_id=uuid.uuid4(),
        method="GET",
        path="/",
    )

    class FailingClient:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def request(self, method, url):
            import httpx
            raise httpx.ConnectError("Connection refused to container")

    monkeypatch.setattr(monitoring_tasks.httpx, "Client", FailingClient)

    result = monitoring_tasks.check_endpoint("http://localhost:9999", endpoint)
    assert result.ok is False
    assert result.status_code is None
    assert "Connection refused" in result.error


# ---------------------------------------------------------------------------
# 3. Docker Stats Parsing Tests
# ---------------------------------------------------------------------------

def test_docker_stats_parsers():
    assert monitoring_tasks._parse_docker_percent("14.52%") == 14.52
    assert monitoring_tasks._parse_docker_percent("invalid") is None

    assert monitoring_tasks._parse_docker_bytes("1.5MiB") == 1.5 * 1048576
    assert monitoring_tasks._parse_docker_bytes("500kB") == 500000

    rx, tx = monitoring_tasks._parse_net_io("12.5KiB / 48.2KiB")
    assert rx == 12.5 * 1024
    assert tx == 48.2 * 1024

    used, total = monitoring_tasks._parse_mem_usage("24.5MiB / 256MiB")
    assert used == 24.5 * 1048576
    assert total == 256 * 1048576


# ---------------------------------------------------------------------------
# 4. Runner Agent Calls in Tasks Tests
# ---------------------------------------------------------------------------

def test_call_runner_deploy_missing_config(monkeypatch):
    monkeypatch.delenv("RUNNER_AGENT_URL", raising=False)
    monkeypatch.delenv("RUNNER_AGENT_TOKEN", raising=False)
    with pytest.raises(RuntimeError, match="Runner Agent configuration is missing"):
        tasks.call_runner_deploy("dep-id", "tag", "proj")


def test_call_runner_deploy_success(monkeypatch):
    monkeypatch.setenv("RUNNER_AGENT_URL", "http://localhost:8765")
    monkeypatch.setenv("RUNNER_AGENT_TOKEN", "test-token")

    class FakeUrlopenResponse:
        status = 200

        def read(self):
            return json.dumps({
                "status": "success",
                "container_id": "abc12345",
                "container_name": "deployflow-app-proj-12345678",
                "host_port": 9100,
                "app_url": "http://localhost:9100",
            }).encode("utf-8")

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    monkeypatch.setattr(tasks, "urlopen", lambda req, timeout: FakeUrlopenResponse())

    res = tasks.call_runner_deploy("dep-id", "deployflow-frontend:abc", "proj")
    assert res["status"] == "success"
    assert res["host_port"] == 9100
    assert res["app_url"] == "http://localhost:9100"


def test_call_runner_health_check_success(monkeypatch):
    monkeypatch.setenv("RUNNER_AGENT_URL", "http://localhost:8765")
    monkeypatch.setenv("RUNNER_AGENT_TOKEN", "test-token")

    class FakeHealthResponse:
        status = 200

        def read(self):
            return json.dumps({
                "status": "healthy",
                "status_code": 200,
                "response_ms": 12.4,
                "retries_needed": 1,
            }).encode("utf-8")

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    monkeypatch.setattr(tasks, "urlopen", lambda req, timeout: FakeHealthResponse())

    res = tasks.call_runner_health_check("http://localhost:9100")
    assert res["status"] == "healthy"
    assert res["status_code"] == 200


# ---------------------------------------------------------------------------
# 5. Rollback API Integration Tests
# ---------------------------------------------------------------------------

def test_rollback_requires_successful_deployment(client, alice, db_session):
    _, ha = alice
    pid = mkproject(client, ha, name="rollback-app")
    dep_data = client.post("/api/v1/deployments", json={"project_id": pid}, headers=ha).json()
    dep_id = dep_data["id"]

    # Deployment is "queued", rollback must return 409
    res = client.post(f"/api/v1/deployments/{dep_id}/rollback", headers=ha)
    assert res.status_code == 409
    assert "Only a successful deployment" in res.json()["error"]["message"]

    # Now mark deployment successful
    with db_session() as db:
        dep = db.get(Deployment, uuid.UUID(dep_id))
        dep.status = "successful"
        db.commit()

    # Now rollback succeeds with 202
    res2 = client.post(f"/api/v1/deployments/{dep_id}/rollback", headers=ha)
    assert res2.status_code == 202
    body = res2.json()
    assert body["version"] == 2
    assert body["trigger"] == "rollback"
    assert body["status"] == "queued"
    assert len(body["stages"]) == 11


def test_rollback_ownership_isolation(client, alice, bob, db_session):
    _, ha = alice
    _, hb = bob
    pid = mkproject(client, ha, name="alice-rollback-app")
    dep_id = client.post("/api/v1/deployments", json={"project_id": pid}, headers=ha).json()["id"]

    with db_session() as db:
        dep = db.get(Deployment, uuid.UUID(dep_id))
        dep.status = "successful"
        db.commit()

    # Bob cannot rollback Alice's deployment
    assert client.post(f"/api/v1/deployments/{dep_id}/rollback", headers=hb).status_code == 404
