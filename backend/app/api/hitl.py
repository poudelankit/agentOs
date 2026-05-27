"""HITL (Human-in-the-Loop) API — approval queue management."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import get_current_user
from app.database import get_db
from app.events.run_event_store import append_event
from app.models.audit_log import AuditLog
from app.models.hitl_request import HitlRequest
from app.models.user import User
from app.config import settings

router = APIRouter(prefix="/api/hitl-requests", tags=["hitl"])


class HitlCreateRequest(BaseModel):
    project_id: uuid.UUID
    run_id: uuid.UUID
    task_id: uuid.UUID | None = None
    request_type: str
    prompt: str
    context_data: dict = {}
    timeout_minutes: int | None = None
    timeout_action: str = "escalate_to_owner"
    assigned_to_user_id: uuid.UUID | None = None


class HitlResolveRequest(BaseModel):
    resolution_payload: dict = {}
    notes: str | None = None


class HitlResponse(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    run_id: uuid.UUID
    task_id: uuid.UUID | None
    request_type: str
    status: str
    prompt: str
    expires_at: datetime
    timeout_action: str
    resolved_at: datetime | None
    created_at: datetime

    class Config:
        from_attributes = True


@router.post("", response_model=HitlResponse, status_code=201)
async def create_hitl_request(
    body: HitlCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    timeout = body.timeout_minutes or settings.DEFAULT_HITL_TIMEOUT_MINUTES
    req = HitlRequest(
        project_id=body.project_id,
        run_id=body.run_id,
        task_id=body.task_id,
        request_type=body.request_type,
        requested_by_type="human_user",
        requested_by_id=str(current_user.id),
        assigned_to_user_id=body.assigned_to_user_id,
        status="pending",
        prompt=body.prompt,
        context_data=body.context_data,
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=timeout),
        timeout_action=body.timeout_action,
    )
    db.add(req)
    await db.flush()

    await append_event(
        db=db, project_id=body.project_id, run_id=body.run_id,
        event_type="human_approval.required",
        actor_type="service", actor_id="hitl_manager",
        payload={"hitl_request_id": str(req.id), "request_type": body.request_type},
        task_id=body.task_id,
    )
    return req


@router.get("", response_model=list[HitlResponse])
async def list_hitl_requests(
    project_id: uuid.UUID | None = None,
    status: str = "pending",
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    query = select(HitlRequest).where(HitlRequest.status == status)
    if project_id:
        query = query.where(HitlRequest.project_id == project_id)
    result = await db.execute(query.order_by(HitlRequest.expires_at))
    return list(result.scalars().all())


@router.post("/{request_id}/approve", response_model=HitlResponse)
async def approve_hitl(
    request_id: uuid.UUID,
    body: HitlResolveRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await _resolve(request_id, "approved", body, current_user, db)


@router.post("/{request_id}/reject", response_model=HitlResponse)
async def reject_hitl(
    request_id: uuid.UUID,
    body: HitlResolveRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await _resolve(request_id, "rejected", body, current_user, db)


@router.post("/{request_id}/extend", response_model=HitlResponse)
async def extend_hitl(
    request_id: uuid.UUID,
    extra_minutes: int = 60,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(HitlRequest).where(HitlRequest.id == request_id))
    req = result.scalar_one_or_none()
    if not req or req.status != "pending":
        raise HTTPException(400, "Request not found or not pending")
    req.expires_at = datetime.now(timezone.utc) + timedelta(minutes=extra_minutes)
    return req


async def _resolve(request_id, new_status, body, current_user, db):
    result = await db.execute(select(HitlRequest).where(HitlRequest.id == request_id))
    req = result.scalar_one_or_none()
    if not req or req.status != "pending":
        raise HTTPException(400, "Request not found or not pending")
    req.status = new_status
    req.resolved_by_user_id = current_user.id
    req.resolved_at = datetime.now(timezone.utc)
    req.resolution_payload = body.resolution_payload

    await append_event(
        db=db, project_id=req.project_id, run_id=req.run_id,
        event_type=f"hitl.{new_status}",
        actor_type="human_user", actor_id=str(current_user.id),
        payload={"hitl_request_id": str(req.id)},
    )
    db.add(AuditLog(
        project_id=req.project_id, run_id=req.run_id,
        actor_type="human_user", actor_id=str(current_user.id),
        action=f"hitl.{new_status}",
        resource_type="hitl_request", resource_id=str(req.id),
    ))
    return req
