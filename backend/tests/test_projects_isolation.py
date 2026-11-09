PROJECT = {"name": "student-app", "description": "x", "source_type": "github",
           "repository": {"owner": "alice", "name": "student-app", "branch": "main"}}


def test_project_crud_and_ownership(client, alice, bob):
    _, ha = alice
    _, hb = bob
    r = client.post("/api/v1/projects", json=PROJECT, headers=ha)
    assert r.status_code == 201
    pid = r.json()["id"]
    assert r.json()["repository"]["connection_status"] == "unlinked"
    assert client.post("/api/v1/projects", json=PROJECT, headers=ha).status_code == 409

    # Bob has the same project name available, but cannot see or touch Alice's.
    assert client.post("/api/v1/projects", json=PROJECT, headers=hb).status_code == 201
    assert client.get(f"/api/v1/projects/{pid}", headers=hb).status_code == 404
    assert client.put(f"/api/v1/projects/{pid}", json={"description": "pwn"}, headers=hb).status_code == 404
    assert client.delete(f"/api/v1/projects/{pid}", headers=hb).status_code == 404
    assert client.get(f"/api/v1/projects/{pid}", headers=ha).status_code == 200

    lst_b = client.get("/api/v1/projects", headers=hb).json()
    assert lst_b["total"] == 1 and lst_b["items"][0]["id"] != pid

    assert client.delete(f"/api/v1/projects/{pid}", headers=ha).status_code == 204
    assert client.get(f"/api/v1/projects/{pid}", headers=ha).status_code == 404


def test_project_requires_auth_and_valid_name(client, alice):
    assert client.get("/api/v1/projects").status_code == 401
    bad = {**PROJECT, "name": "Bad Name!"}
    assert client.post("/api/v1/projects", json=bad, headers=alice[1]).status_code == 422


def test_deployments_isolated_and_queued_only(client, alice, bob):
    _, ha = alice
    _, hb = bob
    pid = client.post("/api/v1/projects", json=PROJECT, headers=ha).json()["id"]
    d = client.post("/api/v1/deployments", json={"project_id": pid}, headers=ha)
    assert d.status_code == 202
    body = d.json()
    assert body["status"] == "queued" and body["version"] == 1
    assert len(body["stages"]) == 12 and all(s["status"] == "pending" for s in body["stages"])
    # Bob cannot deploy, read, or list Alice's deployments
    assert client.post("/api/v1/deployments", json={"project_id": pid}, headers=hb).status_code == 404
    assert client.get(f"/api/v1/deployments/{body['id']}", headers=hb).status_code == 404
    assert client.get(f"/api/v1/deployments/{body['id']}/logs", headers=hb).status_code == 404
    assert client.get("/api/v1/deployments", headers=hb).json()["total"] == 0
    assert client.post(f"/api/v1/deployments/{body['id']}/rollback", headers=ha).status_code == 501
    assert client.post("/api/v1/deployments", json={"project_id": pid}, headers=ha).json()["version"] == 2


def test_notifications_isolated(client, alice, bob, db_session):
    from app.models import Notification, User
    from sqlalchemy import select
    with db_session() as db:
        uid = db.scalar(select(User).where(User.email == "alice@example.com")).id
        n = Notification(user_id=uid, type="deployment_success", title="t", message="m")
        db.add(n); db.commit(); nid = str(n.id)
    assert client.get("/api/v1/notifications", headers=alice[1]).json()["total"] == 1
    assert client.get("/api/v1/notifications", headers=bob[1]).json()["total"] == 0
    assert client.patch(f"/api/v1/notifications/{nid}/read", headers=bob[1]).status_code == 404
    assert client.patch(f"/api/v1/notifications/{nid}/read", headers=alice[1]).json()["is_read"] is True
