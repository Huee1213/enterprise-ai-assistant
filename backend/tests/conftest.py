"""Pytest configuration with isolated SQLite async DB, InMemoryRedis, and Taskiq InMemoryBroker."""

from __future__ import annotations

import os
import tempfile
from collections.abc import AsyncGenerator

import pytest
from httpx import ASGITransport, AsyncClient

_tmpdir = tempfile.mkdtemp(prefix="ent_ai_test_")
os.environ["TESTING"] = "true"
os.environ["ENVIRONMENT"] = "test"
os.environ["JWT_SECRET_KEY"] = "test-secret-key-for-pytest-only-32bytes"
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{_tmpdir}/test.db"
os.environ["USE_INMEMORY_REDIS"] = "true"
os.environ["TASKIQ_INMEMORY"] = "true"
os.environ["UPLOAD_DIR"] = os.path.join(_tmpdir, "docs")
os.environ["AVATAR_DIR"] = os.path.join(_tmpdir, "avatars")
os.environ["EMBEDDING_PROVIDER"] = "openai"
os.environ["EMBEDDING_API_KEY"] = ""
os.environ["LLM_API_KEY"] = ""

from app.core.database import AsyncSessionLocal, Base, engine  # noqa: E402
from app.core.redis import redis_manager  # noqa: E402
from app.main import app  # noqa: E402
from app.services import auth_service  # noqa: E402


@pytest.fixture(autouse=True)
async def _reset_db_and_redis() -> AsyncGenerator[None, None]:
    import app.models  # noqa: F401

    redis_manager.reset_inmemory()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    await auth_service.seed_defaults()
    yield


@pytest.fixture
async def client() -> AsyncGenerator[AsyncClient, None]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest.fixture
async def db_session():
    async with AsyncSessionLocal() as session:
        yield session


async def login_as(
    client: AsyncClient, username: str = "admin", password: str = "Admin@123", *, force: bool = True
) -> dict:
    path = "/api/v1/auth/force-login" if force else "/api/v1/auth/login"
    resp = await client.post(path, json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()
