import hashlib
import hmac
import json

from app.services.github_signature import verify_signature
from tests.test_projects_isolation import PROJECT

SECRET = "whsec_test"


def sign(body: bytes, secret=SECRET) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def test_verify_signature_unit():
    body = b'{"a":1}'
    assert verify_signature(SECRET, body, sign(body))
    assert not verify_signature(SECRET, body, sign(body, "other"))
    assert not verify_signature(SECRET, body, None)
    assert not verify_signature("", body, sign(body, ""))
    assert not verify_signature(SECRET, body, "sha1=abc")


def _push(client, body: dict, delivery: str, sig=None):
    raw = json.dumps(body).encode()
    return client.post("/api/v1/webhooks/github", content=raw, headers={
        "X-Hub-Signature-256": sig or sign(raw), "X-GitHub-Event": "push",
        "X-GitHub-Delivery": delivery, "Content-Type": "application/json"})


def test_webhook_rejects_bad_signature(client):
    r = _push(client, {"ref": "refs/heads/main"}, "d1", sig="sha256=" + "0" * 64)
    assert r.status_code == 401


def test_push_triggers_deployment_once(client, alice):
    _, h = alice
    pid = client.post("/api/v1/projects", json=PROJECT, headers=h).json()["id"]
    payload = {"ref": "refs/heads/main", "after": "a" * 40,
               "repository": {"html_url": "https://github.com/alice/student-app", "full_name": "alice/student-app"}}
    assert _push(client, payload, "delivery-1").json()["status"] == "queued"
    assert _push(client, payload, "delivery-1").json()["status"] == "duplicate"
    deps = client.get("/api/v1/deployments", params={"project_id": pid}, headers=h).json()
    assert deps["total"] == 1 and deps["items"][0]["trigger"] == "webhook" and deps["items"][0]["commit_sha"] == "a" * 40


def test_push_other_branch_or_repo_ignored(client, alice):
    client.post("/api/v1/projects", json=PROJECT, headers=alice[1])
    p = {"ref": "refs/heads/dev", "after": "b" * 40, "repository": {"html_url": "https://github.com/alice/student-app"}}
    assert _push(client, p, "d-branch").json()["status"] == "ignored"
