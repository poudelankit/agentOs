"""
Tests for HITL request lifecycle: create, list, approve, reject.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.hitl_request import HitlRequest


async def _setup_project_and_run(client: AsyncClient, headers: dict) -> tuple[str, str]:
    """Create a project and a run; return (project_id, run_id)."""
    r = await client.post("/api/projects", headers=headers, json={"name": "HITL Project"})
    project_id = r.json()["id"]
    r2 = await client.post(
        f"/api/projects/{project_id}/runs",
        headers=headers,
        json={"user_request": "Build the feature"},
    )
    run_id = r2.json()["id"]
    return project_id, run_id


def _make_hitl(project_id: str, run_id: str, **kwargs) -> HitlRequest:
    """Build a HitlRequest using uuid.UUID objects for FK columns."""
    return HitlRequest(
        id=uuid.uuid4(),
        project_id=uuid.UUID(project_id),
        run_id=uuid.UUID(run_id),
        requested_by_id=uuid.uuid4(),
        **kwargs,
    )


@pytest.mark.asyncio
async def test_list_hitl_requests_empty(client: AsyncClient, auth_headers: dict):
    project_id, _ = await _setup_project_and_run(client, auth_headers)
    response = await client.get(
        f"/api/hitl-requests?project_id={project_id}&status=pending",
        headers=auth_headers,
    )
    assert response.status_code == 200
    assert response.json() == []


@pytest.mark.asyncio
async def test_create_hitl_request(client: AsyncClient, auth_headers: dict, db: AsyncSession):
    project_id, run_id = await _setup_project_and_run(client, auth_headers)

    expires = datetime.now(timezone.utc) + timedelta(hours=24)
    req = _make_hitl(
        project_id, run_id,
        request_type="approval",
        requested_by_type="agent",
        status="pending",
        prompt="Should we proceed with the high-cost option?",
        expires_at=expires,
        timeout_action="pause_run",
    )
    db.add(req)
    await db.commit()

    response = await client.get(
        f"/api/hitl-requests?project_id={project_id}&status=pending",
        headers=auth_headers,
    )
    assert response.status_code == 200
    items = response.json()
    assert len(items) == 1
    assert items[0]["request_type"] == "approval"


@pytest.mark.asyncio
async def test_approve_hitl_request(client: AsyncClient, auth_headers: dict, db: AsyncSession):
    project_id, run_id = await _setup_project_and_run(client, auth_headers)

    expires = datetime.now(timezone.utc) + timedelta(hours=24)
    req = _make_hitl(
        project_id, run_id,
        request_type="tool_permission",
        requested_by_type="agent",
        status="pending",
        prompt="Allow database write access?",
        expires_at=expires,
        timeout_action="auto_reject",
    )
    db.add(req)
    await db.commit()

    response = await client.post(
        f"/api/hitl-requests/{req.id}/approve",
        headers=auth_headers,
        json={},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "approved"


@pytest.mark.asyncio
async def test_reject_hitl_request(client: AsyncClient, auth_headers: dict, db: AsyncSession):
    project_id, run_id = await _setup_project_and_run(client, auth_headers)

    expires = datetime.now(timezone.utc) + timedelta(hours=24)
    req = _make_hitl(
        project_id, run_id,
        request_type="budget",
        requested_by_type="agent",
        status="pending",
        prompt="Approve $500 API spend?",
        expires_at=expires,
        timeout_action="auto_reject",
    )
    db.add(req)
    await db.commit()

    response = await client.post(
        f"/api/hitl-requests/{req.id}/reject",
        headers=auth_headers,
        json={},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "rejected"


@pytest.mark.asyncio
async def test_approve_expired_request_fails(
    client: AsyncClient, auth_headers: dict, db: AsyncSession
):
    project_id, run_id = await _setup_project_and_run(client, auth_headers)

    # Already expired
    expires = datetime.now(timezone.utc) - timedelta(hours=1)
    req = _make_hitl(
        project_id, run_id,
        request_type="approval",
        requested_by_type="agent",
        status="expired",
        prompt="This already expired",
        expires_at=expires,
        timeout_action="auto_reject",
    )
    db.add(req)
    await db.commit()

    response = await client.post(
        f"/api/hitl-requests/{req.id}/approve",
        headers=auth_headers,
        json={},
    )
    assert response.status_code == 400  # Cannot approve expired/resolved
