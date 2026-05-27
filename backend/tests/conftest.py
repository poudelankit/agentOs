"""
Pytest configuration and shared fixtures for AgentOS backend tests.
Uses SQLite (aiosqlite) for in-process testing — no external Postgres needed.
"""
from __future__ import annotations

import asyncio
import sqlite3
import uuid
from typing import AsyncGenerator

# Make aiosqlite accept uuid.UUID objects as bind parameters (SQLite can't natively)
sqlite3.register_adapter(uuid.UUID, str)

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker

from app.database import Base, get_db
from app.main import app
from app.models.user import User
from app.auth.jwt import create_access_token
from passlib.context import CryptContext

_pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def _hash_password(password: str) -> str:
    return _pwd_context.hash(password)


# ── Event loop ────────────────────────────────────────────────────────────────

@pytest.fixture(scope="session")
def event_loop():
    """Single event loop for the whole test session."""
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


# ── In-memory SQLite DB ───────────────────────────────────────────────────────

TEST_DATABASE_URL = "sqlite+aiosqlite:///:memory:"

engine = create_async_engine(
    TEST_DATABASE_URL,
    connect_args={"check_same_thread": False},
)
TestSessionLocal = async_sessionmaker(
    engine, class_=AsyncSession, expire_on_commit=False
)


@pytest_asyncio.fixture(scope="session", autouse=True)
async def create_tables():
    """Create all tables once per test session."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@pytest_asyncio.fixture
async def db() -> AsyncGenerator[AsyncSession, None]:
    """Provide a fresh DB session for each test, rolled back after."""
    async with engine.connect() as conn:
        await conn.begin()
        session = AsyncSession(bind=conn, expire_on_commit=False)
        try:
            yield session
        finally:
            await session.close()
            await conn.rollback()


# ── Override FastAPI DB dependency ────────────────────────────────────────────

@pytest_asyncio.fixture
async def client(db: AsyncSession) -> AsyncGenerator[AsyncClient, None]:
    """Async HTTP client wired to the test DB."""
    async def override_get_db():
        yield db

    app.dependency_overrides[get_db] = override_get_db
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as c:
        yield c
    app.dependency_overrides.clear()


# ── User fixtures ─────────────────────────────────────────────────────────────

@pytest_asyncio.fixture
async def test_user(db: AsyncSession) -> User:
    """A regular test user."""
    user = User(
        email="test@example.com",
        hashed_password=_hash_password("TestPass123"),
        display_name="Test User",
        status="active",
        is_superuser=False,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


@pytest_asyncio.fixture
async def superuser(db: AsyncSession) -> User:
    """A superuser account."""
    user = User(
        email="admin@example.com",
        hashed_password=_hash_password("AdminPass123!"),
        display_name="Admin User",
        status="active",
        is_superuser=True,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


@pytest.fixture(autouse=True)
def mock_enqueue_run(monkeypatch):
    """
    Prevent real Celery dispatch in tests — no Redis available.
    Tests that need the worker can mock execute_run separately.
    """
    monkeypatch.setattr("app.api.runs._enqueue_run", lambda run_id: None)


@pytest_asyncio.fixture
def auth_headers(test_user: User) -> dict[str, str]:
    """Bearer token headers for test_user."""
    token = create_access_token({
        "sub": str(test_user.id),
        "email": test_user.email,
        "is_superuser": test_user.is_superuser,
    })
    return {"Authorization": f"Bearer {token}"}


@pytest_asyncio.fixture
def superuser_headers(superuser: User) -> dict[str, str]:
    """Bearer token headers for superuser."""
    token = create_access_token({
        "sub": str(superuser.id),
        "email": superuser.email,
        "is_superuser": superuser.is_superuser,
    })
    return {"Authorization": f"Bearer {token}"}
