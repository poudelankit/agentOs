"""
Tests for project CRUD and member management.
"""
import uuid

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_create_project(client: AsyncClient, auth_headers: dict):
    response = await client.post("/api/projects", headers=auth_headers, json={
        "name": "Test Project",
        "goal": "Build something awesome",
    })
    assert response.status_code == 201
    data = response.json()
    assert data["name"] == "Test Project"
    assert data["goal"] == "Build something awesome"
    assert data["status"] == "active"
    assert "id" in data


@pytest.mark.asyncio
async def test_list_projects_empty(client: AsyncClient, auth_headers: dict):
    response = await client.get("/api/projects", headers=auth_headers)
    assert response.status_code == 200
    assert isinstance(response.json(), list)


@pytest.mark.asyncio
async def test_list_projects_contains_created(client: AsyncClient, auth_headers: dict):
    await client.post("/api/projects", headers=auth_headers, json={"name": "Proj A"})
    await client.post("/api/projects", headers=auth_headers, json={"name": "Proj B"})

    response = await client.get("/api/projects", headers=auth_headers)
    names = [p["name"] for p in response.json()]
    assert "Proj A" in names
    assert "Proj B" in names


@pytest.mark.asyncio
async def test_get_project(client: AsyncClient, auth_headers: dict):
    create_r = await client.post("/api/projects", headers=auth_headers, json={"name": "Get Me"})
    project_id = create_r.json()["id"]

    response = await client.get(f"/api/projects/{project_id}", headers=auth_headers)
    assert response.status_code == 200
    assert response.json()["id"] == project_id


@pytest.mark.asyncio
async def test_get_project_not_found(client: AsyncClient, auth_headers: dict):
    nonexistent_id = str(uuid.uuid4())
    response = await client.get(f"/api/projects/{nonexistent_id}", headers=auth_headers)
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_update_project(client: AsyncClient, auth_headers: dict):
    create_r = await client.post("/api/projects", headers=auth_headers, json={"name": "Old Name"})
    project_id = create_r.json()["id"]

    response = await client.patch(
        f"/api/projects/{project_id}",
        headers=auth_headers,
        json={"name": "New Name", "goal": "Updated goal"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["name"] == "New Name"
    assert data["goal"] == "Updated goal"


@pytest.mark.asyncio
async def test_delete_project(client: AsyncClient, auth_headers: dict):
    create_r = await client.post("/api/projects", headers=auth_headers, json={"name": "Delete Me"})
    project_id = create_r.json()["id"]

    del_r = await client.delete(f"/api/projects/{project_id}", headers=auth_headers)
    assert del_r.status_code == 204

    get_r = await client.get(f"/api/projects/{project_id}", headers=auth_headers)
    assert get_r.status_code == 404


@pytest.mark.asyncio
async def test_project_unauthenticated(client: AsyncClient):
    response = await client.get("/api/projects")
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_project_members_list(client: AsyncClient, auth_headers: dict):
    create_r = await client.post("/api/projects", headers=auth_headers, json={"name": "Team Project"})
    project_id = create_r.json()["id"]

    response = await client.get(f"/api/projects/{project_id}/members", headers=auth_headers)
    assert response.status_code == 200
    members = response.json()
    # Creator should be owner
    assert any(m["role"] == "owner" for m in members)
