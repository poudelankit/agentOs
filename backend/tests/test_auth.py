"""
Tests for authentication endpoints: register, login, /api/me.
"""
import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_register_success(client: AsyncClient):
    response = await client.post("/api/auth/register", json={
        "email": "new@example.com",
        "password": "Secret123!",
        "display_name": "New User",
    })
    assert response.status_code == 201
    data = response.json()
    # Register returns a TokenResponse
    assert "access_token" in data
    assert data["email"] == "new@example.com"
    assert data["token_type"] == "bearer"
    assert "hashed_password" not in data


@pytest.mark.asyncio
async def test_register_duplicate_email(client: AsyncClient):
    payload = {"email": "dupe@example.com", "password": "Secret123!"}
    r1 = await client.post("/api/auth/register", json=payload)
    assert r1.status_code == 201
    r2 = await client.post("/api/auth/register", json=payload)
    assert r2.status_code == 400  # Email already registered


@pytest.mark.asyncio
async def test_login_success(client: AsyncClient):
    await client.post("/api/auth/register", json={
        "email": "login@example.com",
        "password": "Secret123!",
    })
    response = await client.post("/api/auth/login", json={
        "email": "login@example.com",
        "password": "Secret123!",
    })
    assert response.status_code == 200
    data = response.json()
    assert "access_token" in data
    assert data["token_type"] == "bearer"


@pytest.mark.asyncio
async def test_login_wrong_password(client: AsyncClient):
    await client.post("/api/auth/register", json={
        "email": "pwtest@example.com",
        "password": "CorrectPass1!",
    })
    response = await client.post("/api/auth/login", json={
        "email": "pwtest@example.com",
        "password": "WrongPass999",
    })
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_login_unknown_email(client: AsyncClient):
    response = await client.post("/api/auth/login", json={
        "email": "nobody@example.com",
        "password": "Whatever1!",
    })
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_me_authenticated(client: AsyncClient, auth_headers: dict):
    response = await client.get("/api/me", headers=auth_headers)
    assert response.status_code == 200
    data = response.json()
    assert data["email"] == "test@example.com"


@pytest.mark.asyncio
async def test_me_unauthenticated(client: AsyncClient):
    response = await client.get("/api/me")
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_me_invalid_token(client: AsyncClient):
    response = await client.get("/api/me", headers={"Authorization": "Bearer not.a.real.token"})
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_patch_me(client: AsyncClient, auth_headers: dict):
    response = await client.patch("/api/me", headers=auth_headers, json={
        "display_name": "Updated Name",
    })
    assert response.status_code == 200
    assert response.json()["display_name"] == "Updated Name"
