import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.models import (BuildLog, Deployment, HealthCheck, MonitoringMetric, SecurityReport, User, DeploymentEnvironment,
                        DeploymentStage, PasswordResetToken)
from tests.conftest import PW, register_and_login
from tests.test_projects_isolation import PROJECT


def mkproject(client, h, name="student-app"):
    return client.post("/api/v1/projects", json={**PROJECT, "name": name}, headers=h).json()["id"]


def uid(db_session, email):
    with db_session() as db:
        return db.scalar(select(User).where(User.email == email)).id


# ---------- environment variables ----------
def test_env_vars_masked_encrypted_isolated(client, alice, bob, db_session):
    _, ha = alice
    pid = mkproject(client, ha)
    url = f"/api/v1/projects/{pid}/env"
    assert client.get(url, headers=ha).json()["variables"] == []
    assert client.put(url, json={"name": "DB_PASSWORD", "value": "s3cr3t-value"}, headers=ha).status_code == 204
    r = client.get(url, headers=ha)
    assert "s3cr3t-value" not in r.text and r.json()["variables"][0]["name"] == "DB_PASSWORD"
    with db_session() as db:
        raw = db.scalar(select(DeploymentEnvironment.env_vars_encrypted))
        assert raw and "s3cr3t-value" not in raw
    assert client.put(url, json={"name": "bad name", "value": "x"}, headers=ha).status_code == 422
    assert client.get(url, headers=bob[1]).status_code == 404
    assert client.put(url, json={"name": "X", "value": "y"}, headers=bob[1]).status_code == 404
    assert client.delete(f"{url}/DB_PASSWORD", headers=bob[1]).status_code == 404
    assert client.delete(f"{url}/DB_PASSWORD", headers=ha).status_code == 204
    assert client.delete(f"{url}/DB_PASSWORD", headers=ha).status_code == 404
    audit = client.get("/api/v1/logs/system", headers=ha).json()["items"]
    assert any(a["action"] == "env.set" for a in audit) and "s3cr3t-value" not in str(audit)


# ---------- project edit + derived status ----------
def test_project_edit_and_app_status(client, alice):
    _, h = alice
    r = client.post("/api/v1/projects", json={**PROJECT, "environment": "prod", "framework": "flask"}, headers=h).json()
    assert r["environment"] == "prod" and r["detected_framework"] == "flask" and r["app_status"] == "not_deployed"
    pid = r["id"]
    u = client.put(f"/api/v1/projects/{pid}", json={"environment": "dev", "framework": "django"}, headers=h).json()
    assert u["environment"] == "dev" and u["detected_framework"] == "django"
    assert client.put(f"/api/v1/projects/{pid}", json={"framework": "cobol"}, headers=h).status_code == 422
    client.post("/api/v1/deployments", json={"project_id": pid}, headers=h)
    assert client.get(f"/api/v1/projects/{pid}", headers=h).json()["app_status"] == "queued"


# ---------- dashboard ----------
def test_dashboard_empty_reports_unavailable_not_zero(client, alice):
    d = client.get("/api/v1/dashboard/summary", headers=alice[1]).json()
    assert d["applications"]["total"] == 0 and d["deployments"]["total"] == 0
    assert d["uptime_percent_24h"] is None and d["cpu_percent"] is None and d["memory_percent"] is None


def test_dashboard_real_data_and_isolation(client, alice, bob, db_session):
    _, ha = alice
    pid = mkproject(client, ha)
    dep_id = client.post("/api/v1/deployments", json={"project_id": pid}, headers=ha).json()["id"]
    with db_session() as db:
        dep = db.get(Deployment, __import__("uuid").UUID(dep_id))
        dep.status = "successful"
        for ok in (True, True, True, False):
            db.add(HealthCheck(project_id=dep.project_id, ok=ok, status_code=200 if ok else 500, response_ms=100))
        db.add(MonitoringMetric(project_id=dep.project_id, metric_name="cpu_percent", value=42.0))
        db.add(SecurityReport(deployment_id=dep.id, critical=1, high=2, medium=3, low=4))
        db.commit()
    d = client.get("/api/v1/dashboard/summary", headers=ha).json()
    assert d["deployments"]["successful"] == 1 and d["applications"]["running"] == 1
    assert d["uptime_percent_24h"] == 75.0 and d["cpu_percent"] == 42.0 and d["memory_percent"] is None
    assert d["security"]["critical"] == 1 and d["security"]["scanned_projects"] == 1
    assert len(d["deployments_per_day"]) == 1
    b = client.get("/api/v1/dashboard/summary", headers=bob[1]).json()
    assert b["deployments"]["total"] == 0 and b["uptime_percent_24h"] is None and b["security"]["critical"] == 0


# ---------- monitoring / API health ----------
def test_endpoints_crud_validation_isolation(client, alice, bob):
    _, ha = alice
    pid = mkproject(client, ha)
    base = f"/api/v1/monitoring/projects/{pid}/endpoints"
    r = client.post(base, json={"method": "GET", "path": "/health", "interval_seconds": 30}, headers=ha)
    assert r.status_code == 201
    eid = r.json()["id"]
    assert client.post(base, json={"path": "/health"}, headers=ha).status_code == 409
    for bad in ({"method": "DELETE", "path": "/x"}, {"method": "POST", "path": "/x"}, {"path": "http://evil"},
                {"path": "/a/../b"}, {"path": "/x", "interval_seconds": 1}):
        assert client.post(base, json=bad, headers=ha).status_code == 422, bad
    assert client.get(base, headers=bob[1]).status_code == 404
    assert client.delete(f"{base}/{eid}", headers=bob[1]).status_code == 404
    assert client.put(f"{base}/{eid}", json={"path": "/ping", "method": "head"}, headers=ha).json()["method"] == "HEAD"
    assert client.delete(f"{base}/{eid}", headers=ha).status_code == 204
    assert client.get(base, headers=ha).json() == []


def test_health_history_stats_and_metrics(client, alice, bob, db_session):
    _, ha = alice
    pid = mkproject(client, ha)
    eid = client.post(f"/api/v1/monitoring/projects/{pid}/endpoints", json={"path": "/health"}, headers=ha).json()["id"]
    empty = client.get(f"/api/v1/monitoring/projects/{pid}/health", headers=ha).json()
    assert empty["uptime_percent"] is None and empty["checks"] == 0
    import uuid
    with db_session() as db:
        for i, (ok, code, ms) in enumerate([(True, 200, 80), (True, 200, 120), (False, 503, 900)]):
            db.add(HealthCheck(project_id=uuid.UUID(pid), endpoint_id=uuid.UUID(eid), ok=ok, status_code=code, response_ms=ms,
                               checked_at=datetime.now(timezone.utc) - timedelta(minutes=10 - i)))
        db.add(MonitoringMetric(project_id=uuid.UUID(pid), metric_name="memory_percent", value=55))
        db.commit()
    h = client.get(f"/api/v1/monitoring/projects/{pid}/health", headers=ha).json()
    assert h["checks"] == 3 and h["failures"] == 1 and h["status_codes"] == {"200": 2, "503": 1}
    assert h["uptime_percent"] == 66.67 and h["error_rate_percent"] == 33.33
    c = client.get(f"/api/v1/monitoring/projects/{pid}/endpoints/{eid}/checks", headers=ha).json()
    assert len(c["checks"]) == 3 and c["endpoint"]["stats"]["avg_response_ms"] == 366.7
    m = client.get(f"/api/v1/monitoring/projects/{pid}/metrics", params={"hours": 6}, headers=ha).json()
    assert m["series"]["memory_percent"][0]["value"] == 55 and m["series"]["cpu_percent"] == []
    for path in ("health", "metrics", "endpoints"):
        assert client.get(f"/api/v1/monitoring/projects/{pid}/{path}", headers=bob[1]).status_code == 404
    assert client.get(f"/api/v1/monitoring/projects/{pid}/endpoints/{eid}/checks", headers=bob[1]).status_code == 404
    ov = client.get("/api/v1/monitoring/overview", headers=ha).json()
    assert ov["projects"][0]["checks"] == 3
    assert client.get("/api/v1/monitoring/overview", headers=bob[1]).json()["projects"] == []


# ---------- logs & security ----------
def test_logs_filter_search_isolation(client, alice, bob, db_session):
    import uuid
    _, ha = alice
    pid = mkproject(client, ha)
    dep_id = client.post("/api/v1/deployments", json={"project_id": pid}, headers=ha).json()["id"]
    with db_session() as db:
        for src, lvl, msg in [("build", "INFO", "npm install done"), ("build", "ERROR", "Build failed: 100% broken"),
                              ("deploy", "INFO", "container started"), ("app", "WARN", "slow query")]:
            db.add(BuildLog(deployment_id=uuid.UUID(dep_id), source=src, level=lvl, message=msg, stage="build"))
        db.commit()
    g = lambda **p: client.get("/api/v1/logs", params=p, headers=ha).json()
    assert g()["total"] == 4
    assert g(source="build")["total"] == 2 and g(source="build,deploy")["total"] == 3
    assert g(level="error")["items"][0]["message"].startswith("Build failed")
    assert g(q="100%")["total"] == 1 and g(q="NPM")["total"] == 1
    assert g(deployment_id=dep_id)["total"] == 4 and g(project_id=pid)["items"][0]["project_name"] == "student-app"
    assert client.get("/api/v1/logs", headers=bob[1]).json()["total"] == 0
    assert client.get(f"/api/v1/deployments/{dep_id}/logs", headers=bob[1]).status_code == 404


def test_security_reports_isolation(client, alice, bob, db_session):
    import uuid
    _, ha = alice
    pid = mkproject(client, ha)
    dep_id = client.post("/api/v1/deployments", json={"project_id": pid}, headers=ha).json()["id"]
    with db_session() as db:
        r = SecurityReport(deployment_id=uuid.UUID(dep_id), critical=0, high=1, policy_passed=True,
                           report={"Results": [{"Target": "alpine"}]})
        db.add(r); db.commit(); rid = str(r.id)
    lst = client.get("/api/v1/security/reports", headers=ha).json()
    assert lst["total"] == 1 and lst["items"][0]["high"] == 1
    assert client.get(f"/api/v1/security/reports/{rid}", headers=ha).json()["report"]["Results"][0]["Target"] == "alpine"
    assert client.get("/api/v1/security/reports", headers=bob[1]).json()["total"] == 0
    assert client.get(f"/api/v1/security/reports/{rid}", headers=bob[1]).status_code == 404


# ---------- profile / settings / password ----------
def test_profile_prefs_github_status(client, alice):
    _, h = alice
    assert client.put("/api/v1/auth/me", json={"full_name": "Alice Renamed"}, headers=h).json()["full_name"] == "Alice Renamed"
    p = client.get("/api/v1/settings/notifications", headers=h).json()
    assert p["email_enabled"] is False and p["cpu_threshold_percent"] == 85
    assert client.put("/api/v1/settings/notifications", json={**p, "cpu_threshold_percent": 70}, headers=h).json()["cpu_threshold_percent"] == 70
    assert client.put("/api/v1/settings/notifications", json={**p, "cpu_threshold_percent": 500}, headers=h).status_code == 422
    assert client.get("/api/v1/settings/notifications", headers=h).json()["cpu_threshold_percent"] == 70
    g = client.get("/api/v1/github/status", headers=h).json()
    assert g["install_flow_implemented"] is False and g["connections"] == []


def test_change_password_revokes_old_sessions(client, alice):
    tokens, h = alice
    NEW = "N3wStrongPassword"
    assert client.post("/api/v1/auth/change-password", json={"current_password": "wrong", "new_password": NEW}, headers=h).status_code == 400
    r = client.post("/api/v1/auth/change-password", json={"current_password": PW, "new_password": NEW}, headers=h)
    assert r.status_code == 200
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]}).status_code == 401
    assert client.post("/api/v1/auth/login", json={"email": "alice@example.com", "password": NEW}).status_code == 200
    assert client.post("/api/v1/auth/login", json={"email": "alice@example.com", "password": PW}).status_code == 401


def test_forgot_and_reset_password(client, alice, db_session, monkeypatch, caplog):
    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(), "log_reset_links", True)
    unknown = client.post("/api/v1/auth/forgot-password", json={"email": "nobody@example.com"})
    known = client.post("/api/v1/auth/forgot-password", json={"email": "alice@example.com"})
    assert unknown.status_code == known.status_code == 202 and unknown.json() == known.json()  # no enumeration
    with caplog.at_level(logging.WARNING, logger="deployflow.auth"):
        client.post("/api/v1/auth/forgot-password", json={"email": "alice@example.com"})
    token = caplog.records[-1].args[1]
    NEW = "Res3tPassword99"
    bad = {"token": token, "new_password": NEW, "confirm_password": "different1A"}
    assert client.post("/api/v1/auth/reset-password", json=bad).status_code == 422
    assert client.post("/api/v1/auth/reset-password", json={"token": "x" * 30, "new_password": NEW, "confirm_password": NEW}).status_code == 400
    ok = {"token": token, "new_password": NEW, "confirm_password": NEW}
    assert client.post("/api/v1/auth/reset-password", json=ok).status_code == 204
    assert client.post("/api/v1/auth/reset-password", json=ok).status_code == 400  # single use
    assert client.post("/api/v1/auth/login", json={"email": "alice@example.com", "password": NEW}).status_code == 200
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": alice[0]["refresh_token"]}).status_code == 401


def test_manual_framework_clears_needs_configuration(client, alice):
    import io, zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("README", "x")
    h = alice[1]
    r = client.post("/api/v1/uploads/zip", data={"project_name": "mystery", "environment": "prod"}, headers=h,
                    files={"file": ("a.zip", buf.getvalue(), "application/zip")}).json()
    pid = r["project_id"]
    assert r["status"] == "needs_configuration"
    assert client.get(f"/api/v1/projects/{pid}", headers=h).json()["environment"] == "prod"
    assert client.post("/api/v1/deployments", json={"project_id": pid}, headers=h).status_code == 409
    assert client.put(f"/api/v1/projects/{pid}", json={"framework": "flask"}, headers=h).json()["status"] == "ready"
    assert client.post("/api/v1/deployments", json={"project_id": pid}, headers=h).status_code == 202
