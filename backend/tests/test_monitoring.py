
import uuid

from sqlalchemy import select

from app.models import DeploymentEnvironment
from tests.test_frontend_api import mkproject


def test_monitoring_target_configuration(client, alice, bob, db_session):
    _, headers = alice
    project_id = mkproject(client, headers)

    url = f"/api/v1/monitoring/projects/{project_id}/target"

    response = client.get(url, headers=headers)
    assert response.status_code == 200
    assert response.json()["configured"] is False

    response = client.put(
        url,
        json={"public_url": "https://example.com"},
        headers=headers,
    )
    assert response.status_code == 200
    assert response.json()["public_url"] == "https://example.com"

    response = client.get(url, headers=headers)
    assert response.status_code == 200
    assert response.json()["configured"] is True

    response = client.put(
        url,
        json={"public_url": "ftp://example.com"},
        headers=headers,
    )
    assert response.status_code == 422

    assert client.get(url, headers=bob[1]).status_code == 404

    with db_session() as db:
        environment = db.scalar(
            select(DeploymentEnvironment).where(
                DeploymentEnvironment.project_id == uuid.UUID(project_id)
            )
        )
        assert environment is not None
        assert environment.public_url == "https://example.com"





from types import SimpleNamespace

import pytest

from app.workers import monitoring_tasks


def test_monitoring_collector_rejects_private_addresses(monkeypatch):
    monkeypatch.setattr(
        monitoring_tasks.socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            (None, None, None, None, ("127.0.0.1", 80))
        ],
    )

    with pytest.raises(ValueError, match="Private or internal"):
        monitoring_tasks.validate_public_target("http://localhost")


def test_monitoring_collector_records_success(monkeypatch):
    endpoint = SimpleNamespace(
        id="endpoint-id",
        project_id="project-id",
        method="GET",
        path="/health",
    )

    monkeypatch.setattr(
        monitoring_tasks,
        "validate_public_target",
        lambda url: "https://example.com",
    )

    class FakeResponse:
        status_code = 200

    class FakeClient:
        def __init__(self, **kwargs):
            assert kwargs["follow_redirects"] is False

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def request(self, method, url):
            assert method == "GET"
            assert url == "https://example.com/health"
            return FakeResponse()

    monkeypatch.setattr(monitoring_tasks.httpx, "Client", FakeClient)

    result = monitoring_tasks.check_endpoint(
        "https://example.com",
        endpoint,
    )

    assert result.ok is True
    assert result.status_code == 200
    assert result.response_ms is not None
    assert result.error is None


def test_monitoring_interval_due():
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc)

    assert monitoring_tasks._is_due(None, 60, now) is True
    assert monitoring_tasks._is_due(
        now - timedelta(seconds=61), 60, now
    ) is True
    assert monitoring_tasks._is_due(
        now - timedelta(seconds=20), 60, now
    ) is False
