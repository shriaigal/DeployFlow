import os
import tempfile

_tmp = tempfile.mkdtemp(prefix="deployflow-test-")
os.environ.update({
    "JWT_SECRET_KEY": "test-secret-key-test-secret-key-1234567890",
    "STORAGE_DIR": _tmp,
    "GITHUB_WEBHOOK_SECRET": "whsec_test",
    "DATABASE_URL": "sqlite://",
    "REDIS_URL": "memory://",
})

from unittest.mock import MagicMock
from app.workers.celery_app import celery_app
celery_app.conf.update(
    broker_url="memory://",
    result_backend=None,
    task_always_eager=False,
)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.core.db import enable_sqlite_fk, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base  # noqa: E402


@pytest.fixture(autouse=True)
def mock_celery_delay(monkeypatch):
    from app.workers import tasks
    monkeypatch.setattr(tasks.process_deployment, "delay", MagicMock())


@pytest.fixture()
def db_session():
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    enable_sqlite_fk(eng)
    Base.metadata.create_all(eng)
    Session = sessionmaker(bind=eng, autoflush=False, expire_on_commit=False)
    yield Session
    eng.dispose()


@pytest.fixture()
def client(db_session):
    def _get_db():
        db = db_session()
        try:
            yield db
        finally:
            db.close()
    app.dependency_overrides[get_db] = _get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


PW = "Str0ngPassword1"


def register_and_login(client, email="a@example.com", name="Alice Example"):
    r = client.post("/api/v1/auth/register", json={"full_name": name, "email": email, "password": PW, "confirm_password": PW})
    assert r.status_code == 201, r.text
    r = client.post("/api/v1/auth/login", json={"email": email, "password": PW})
    assert r.status_code == 200, r.text
    tokens = r.json()
    return tokens, {"Authorization": f"Bearer {tokens['access_token']}"}


@pytest.fixture()
def alice(client):
    return register_and_login(client, "alice@example.com")


@pytest.fixture()
def bob(client):
    return register_and_login(client, "bob@example.com", "Bob Example")
