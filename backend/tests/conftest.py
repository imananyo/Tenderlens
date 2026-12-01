import os
import shutil
import tempfile
from pathlib import Path

import pytest

_TMP = Path(tempfile.mkdtemp(prefix="tenderlens-test-"))
os.environ.update({
    "ENVIRONMENT": "test",
    "DATA_DIR": str(_TMP),
    # SQLite by default; set TEST_DATABASE_URL (an empty, throwaway PostgreSQL database) to run the suite on PostgreSQL.
    "DATABASE_URL": os.environ.get("TEST_DATABASE_URL", ""),
    "LLM_PROVIDER": "none",
    "SCHEDULER_ENABLED": "false",
    "SEED_DEMO_DATA": "false",
    "ENFORCE_PLAN_LIMITS": "true",  # a local .env may switch quotas off; tests exercise them
    "SECRET_KEY": "test-secret",
    "ADMIN_EMAIL": "admin@test.local",
    "ADMIN_PASSWORD": "Admin@12345",
})

from fastapi.testclient import TestClient  # noqa: E402

from app.core.config import get_settings  # noqa: E402

get_settings.cache_clear()

from app.bootstrap import migrate, seed  # noqa: E402
from app.main import create_app  # noqa: E402

DEMO_COUNT = 500


@pytest.fixture(scope="session")
def app():
    migrate()
    seed(demo=True, demo_count=DEMO_COUNT)
    application = create_app(run_lifespan=False)
    yield application
    shutil.rmtree(_TMP, ignore_errors=True)


@pytest.fixture(scope="session")
def client(app):
    return TestClient(app)


def _signup(client, email, company="Test Co"):
    r = client.post("/api/auth/signup", json={"email": email, "password": "Passw0rd!x", "full_name": "Test User", "company_name": company})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="session")
def auth(client):
    return _signup(client, "user1@test.local")


@pytest.fixture()
def new_user(client):
    import uuid

    return _signup(client, f"u-{uuid.uuid4().hex[:8]}@test.local")


@pytest.fixture(scope="session")
def admin(client):
    r = client.post("/api/auth/login", json={"email": "admin@test.local", "password": "Admin@12345"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture(scope="session")
def db():
    from app.core.db import SessionLocal

    s = SessionLocal()
    yield s
    s.close()
