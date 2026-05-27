"""
Tests for run creation, status transitions, and task retrieval.
"""
import uuid

import pytest
from httpx import AsyncClient


async def _create_project(client: AsyncClient, headers: dict, name: str = "Test Project") -> str:
    r = await client.post("/api/projects", headers=headers, json={"name": name})
    assert r.status_code == 201
    return r.json()["id"]


@pytest.mark.asyncio
async def test_create_run(client: AsyncClient, auth_headers: dict):
    project_id = await _create_project(client, auth_headers)
    response = await client.post(
        f"/api/projects/{project_id}/runs",
        headers=auth_headers,
        json={"user_request": "Design the API"},
    )
    assert response.status_code == 201
    data = response.json()
    assert data["user_request"] == "Design the API"
    assert data["status"] == "created"
    assert data["project_id"] == project_id


@pytest.mark.asyncio
async def test_list_runs(client: AsyncClient, auth_headers: dict):
    project_id = await _create_project(client, auth_headers, "Runs Project")

    await client.post(f"/api/projects/{project_id}/runs", headers=auth_headers,
                      json={"user_request": "Task A"})
    await client.post(f"/api/projects/{project_id}/runs", headers=auth_headers,
                      json={"user_request": "Task B"})

    response = await client.get(f"/api/projects/{project_id}/runs", headers=auth_headers)
    assert response.status_code == 200
    requests = [r["user_request"] for r in response.json()]
    assert "Task A" in requests
    assert "Task B" in requests


@pytest.mark.asyncio
async def test_get_run(client: AsyncClient, auth_headers: dict):
    project_id = await _create_project(client, auth_headers)
    create_r = await client.post(
        f"/api/projects/{project_id}/runs",
        headers=auth_headers,
        json={"user_request": "Get this run"},
    )
    run_id = create_r.json()["id"]

    response = await client.get(f"/api/runs/{run_id}", headers=auth_headers)
    assert response.status_code == 200
    assert response.json()["id"] == run_id


@pytest.mark.asyncio
async def test_cancel_run(client: AsyncClient, auth_headers: dict):
    project_id = await _create_project(client, auth_headers)
    create_r = await client.post(
        f"/api/projects/{project_id}/runs",
        headers=auth_headers,
        json={"user_request": "Cancel me"},
    )
    run_id = create_r.json()["id"]

    cancel_r = await client.post(f"/api/runs/{run_id}/cancel", headers=auth_headers)
    assert cancel_r.status_code == 200
    assert cancel_r.json()["status"] == "cancelled"


@pytest.mark.asyncio
async def test_get_run_tasks_empty(client: AsyncClient, auth_headers: dict):
    project_id = await _create_project(client, auth_headers)
    create_r = await client.post(
        f"/api/projects/{project_id}/runs",
        headers=auth_headers,
        json={"user_request": "No tasks yet"},
    )
    run_id = create_r.json()["id"]

    response = await client.get(f"/api/runs/{run_id}/tasks", headers=auth_headers)
    assert response.status_code == 200
    assert response.json() == []


@pytest.mark.asyncio
async def test_get_run_events_empty(client: AsyncClient, auth_headers: dict):
    project_id = await _create_project(client, auth_headers)
    create_r = await client.post(
        f"/api/projects/{project_id}/runs",
        headers=auth_headers,
        json={"user_request": "No events yet"},
    )
    run_id = create_r.json()["id"]

    response = await client.get(f"/api/runs/{run_id}/events", headers=auth_headers)
    assert response.status_code == 200
    assert isinstance(response.json(), list)


@pytest.mark.asyncio
async def test_run_not_found(client: AsyncClient, auth_headers: dict):
    nonexistent_id = str(uuid.uuid4())
    response = await client.get(f"/api/runs/{nonexistent_id}", headers=auth_headers)
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_pause_non_running_run_fails(client: AsyncClient, auth_headers: dict):
    """Pausing a 'created' run should fail (not running yet)."""
    project_id = await _create_project(client, auth_headers)
    create_r = await client.post(
        f"/api/projects/{project_id}/runs",
        headers=auth_headers,
        json={"user_request": "Pause attempt"},
    )
    run_id = create_r.json()["id"]

    pause_r = await client.post(f"/api/runs/{run_id}/pause", headers=auth_headers)
    assert pause_r.status_code in (400, 409)


@pytest.mark.asyncio
async def test_interrupt_run(client: AsyncClient, auth_headers: dict):
    project_id = await _create_project(client, auth_headers)
    create_r = await client.post(
        f"/api/projects/{project_id}/runs",
        headers=auth_headers,
        json={"user_request": "Interrupt me"},
    )
    run_id = create_r.json()["id"]

    response = await client.post(
        f"/api/runs/{run_id}/interrupt",
        headers=auth_headers,
        json={"message": "Change focus to mobile-first", "interrupt_type": "new_context"},
    )
    assert response.status_code in (200, 201)
