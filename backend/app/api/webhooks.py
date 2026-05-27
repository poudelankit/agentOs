"""Webhooks API — CRUD, test delivery, delivery history."""
from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import ProjectPermission, get_current_user
from app.database import get_db
from app.models.project_member import ProjectMember
from app.models.user import User
from app.models.webhook_delivery import WebhookDelivery
from app.models.webhook_endpoint import WebhookEndpoint

router = APIRouter(tags=["webhooks"])

VALID_EVENTS = [
    "run.created", "run.completed", "run.failed", "run.paused", "run.cancelled",
    "task.output_ready", "task.approved", "task.revision_required",
    "human_approval.required", "human_interrupt.received",
    "deviation.detected", "decision.approved", "memory.committed",
]


class WebhookCreateRequest(BaseModel):
    name: str
    url: str
    secret_ref: str = "WEBHOOK_SECRET"
    events: list[str]
    headers: dict = {}


class WebhookResponse(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    name: str
    url: str
    events: list
    is_active: bool
    created_at: datetime

    class Config:
        from_attributes = True


class DeliveryResponse(BaseModel):
    id: uuid.UUID
    webhook_id: uuid.UUID
    run_event_id: uuid.UUID
    status: str
    attempt_count: int
    response_status: int | None
    error_message: str | None
    created_at: datetime

    class Config:
        from_attributes = True


@router.post("/api/projects/{project_id}/webhooks", response_model=WebhookResponse, status_code=201)
async def create_webhook(
    project_id: uuid.UUID,
    body: WebhookCreateRequest,
    membership: ProjectMember = Depends(ProjectPermission("webhook.manage")),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    invalid = [e for e in body.events if e not in VALID_EVENTS]
    if invalid:
        raise HTTPException(400, f"Invalid event types: {invalid}")

    ep = WebhookEndpoint(
        project_id=project_id,
        name=body.name,
        url=body.url,
        secret_ref=body.secret_ref,
        events=body.events,
        headers=body.headers,
        created_by_user_id=current_user.id,
    )
    db.add(ep)
    return ep


@router.get("/api/projects/{project_id}/webhooks", response_model=list[WebhookResponse])
async def list_webhooks(
    project_id: uuid.UUID,
    _: ProjectMember = Depends(ProjectPermission("project.read")),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(WebhookEndpoint).where(WebhookEndpoint.project_id == project_id)
    )
    return list(result.scalars().all())


@router.get("/api/webhooks/{webhook_id}/deliveries", response_model=list[DeliveryResponse])
async def get_deliveries(
    webhook_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(WebhookDelivery)
        .where(WebhookDelivery.webhook_id == webhook_id)
        .order_by(WebhookDelivery.created_at.desc())
        .limit(100)
    )
    return list(result.scalars().all())


@router.delete("/api/webhooks/{webhook_id}", status_code=204)
async def delete_webhook(
    webhook_id: uuid.UUID,
    _: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(WebhookEndpoint).where(WebhookEndpoint.id == webhook_id))
    ep = result.scalar_one_or_none()
    if not ep:
        raise HTTPException(404, "Webhook not found")
    await db.delete(ep)


@router.post("/api/webhooks/{webhook_id}/test")
async def test_webhook(webhook_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(WebhookEndpoint).where(WebhookEndpoint.id == webhook_id))
    ep = result.scalar_one_or_none()
    if not ep:
        raise HTTPException(404, "Webhook not found")
    import httpx, json
    test_payload = json.dumps({"event_type": "webhook.test", "project_id": str(ep.project_id)})
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(ep.url, content=test_payload,
                                     headers={"Content-Type": "application/json"})
        return {"status": "delivered", "response_status": resp.status_code}
    except Exception as exc:
        return {"status": "failed", "error": str(exc)}
