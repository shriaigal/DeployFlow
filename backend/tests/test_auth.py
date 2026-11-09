import jwt
from app.core.config import get_settings
from tests.conftest import PW, register_and_login


def test_register_validation(client):
    bad = {"full_name": "A B", "email": "not-an-email", "password": "short", "confirm_password": "short"}
    r = client.post("/api/v1/auth/register", json=bad)
    assert r.status_code == 422 and r.json()["error"]["message"] == "Validation failed"
    mismatch = {"full_name": "A B", "email": "x@example.com", "password": PW, "confirm_password": PW + "x"}
    assert client.post("/api/v1/auth/register", json=mismatch).status_code == 422


def test_duplicate_email_and_no_password_leak(client):
    body = {"full_name": "A B", "email": "d@example.com", "password": PW, "confirm_password": PW}
    r = client.post("/api/v1/auth/register", json=body)
    assert r.status_code == 201 and "password" not in r.text
    assert client.post("/api/v1/auth/register", json=body).status_code == 409


def test_login_wrong_password(client, alice):
    r = client.post("/api/v1/auth/login", json={"email": "alice@example.com", "password": "Wrong12345678"})
    assert r.status_code == 401


def test_me_requires_valid_jwt(client, alice):
    _, h = alice
    assert client.get("/api/v1/auth/me", headers=h).json()["email"] == "alice@example.com"
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/auth/me", headers={"Authorization": "Bearer garbage"}).status_code == 401
    forged = jwt.encode({"sub": "00000000-0000-0000-0000-000000000000", "type": "access", "exp": 9999999999}, "x" * 40, algorithm="HS256")
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {forged}"}).status_code == 401


def test_expired_token_rejected(client, alice):
    import time
    s = get_settings()
    tok = jwt.encode({"sub": "x", "type": "access", "exp": int(time.time()) - 10}, s.jwt_secret_key, algorithm="HS256")
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok}"}).status_code == 401


def test_refresh_rotation_and_reuse_detection(client, alice):
    tokens, _ = alice
    r = client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert r.status_code == 200
    new = r.json()
    # replaying the old token is rejected and revokes the family
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]}).status_code == 401
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": new["refresh_token"]}).status_code == 401


def test_logout_revokes_refresh(client, alice):
    tokens, _ = alice
    assert client.post("/api/v1/auth/logout", json={"refresh_token": tokens["refresh_token"]}).status_code == 204
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]}).status_code == 401
