"""
Async webhook dispatcher with HMAC signing, retry, and outbox delivery.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any

import httpx
from sqlalchemy import select

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

RETRY_DELAYS = [0, 60, 300, 900, 3600]  # seconds: immediately, 1min, 5min, 15min, 1hr


def _sign_payload(payload: str, secret: str) -> str:
    return hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest()


async def dispatch_event_to_webhooks(
    *,
    db: "AsyncSession",
    project_id: uuid.UUID,
    run_event_id: uuid.UUID,
    event_type: str,
    event_payload: dict[str, Any],
) -> None:
    """
    Find all active webhook endpoints subscribed to this event_type
    and create pending WebhookDelivery rows for the background worker to process.
    """
    from app.models.webhook_delivery import WebhookDelivery
    from app.models.webhook_endpoint import WebhookEndpoint

    result = await db.execute(
        select(WebhookEndpoint).where(
            WebhookEndpoint.project_id == project_id,
            WebhookEndpoint.is_active.is_(True),
        )
    )
    endpoints = result.scalars().all()

    for ep in endpoints:
        if event_type not in (ep.events or []):
            continue
        idempotency_key = f"{ep.id}:{run_event_id}"
        # Avoid duplicate deliveries
        existing = await db.execute(
            select(WebhookDelivery).where(
                WebhookDelivery.webhook_id == ep.id,
                WebhookDelivery.run_event_id == run_event_id,
            )
        )
        if existing.scalar_one_or_none():
            continue

        delivery = WebhookDelivery(
            webhook_id=ep.id,
            run_event_id=run_event_id,
            status="pending",
            attempt_count=0,
            idempotency_key=idempotency_key,
            next_attempt_at=datetime.now(timezone.utc),
        )
        db.add(delivery)

    await db.flush()


async def attempt_delivery(
    *,
    db: "AsyncSession",
    delivery_id: uuid.UUID,
) -> bool:
    """
    Attempt a single webhook delivery. Returns True on success.
    Updates delivery row with status, response, and schedules retry if needed.
    """
    from app.models.webhook_delivery import WebhookDelivery
    from app.models.webhook_endpoint import WebhookEndpoint
    from app.models.run_event import RunEvent
    from app.config import settings

    result = await db.execute(
        select(WebhookDelivery).where(WebhookDelivery.id == delivery_id)
    )
    delivery = result.scalar_one_or_none()
    if not delivery:
        return False

    ep_result = await db.execute(
        select(WebhookEndpoint).where(WebhookEndpoint.id == delivery.webhook_id)
    )
    endpoint = ep_result.scalar_one_or_none()
    if not endpoint:
        delivery.status = "failed"
        delivery.error_message = "Endpoint not found"
        return False

    ev_result = await db.execute(
        select(RunEvent).where(RunEvent.id == delivery.run_event_id)
    )
    event = ev_result.scalar_one_or_none()
    if not event:
        delivery.status = "failed"
        return False

    payload_dict = {
        "event_id": str(event.id),
        "event_type": event.event_type,
        "project_id": str(event.project_id),
        "run_id": str(event.run_id),
        "sequence": event.sequence,
        "created_at": event.created_at.isoformat(),
        "payload": event.payload,
    }
    payload_str = json.dumps(payload_dict)
    timestamp = datetime.now(timezone.utc).isoformat()

    # HMAC signing
    secret = settings.WEBHOOK_SIGNING_SECRET or endpoint.secret_ref
    signature = _sign_payload(payload_str, secret)

    headers = {
        "Content-Type": "application/json",
        "X-AgentOS-Signature": f"sha256={signature}",
        "X-AgentOS-Timestamp": timestamp,
        "X-AgentOS-Event-Id": str(event.id),
        "X-AgentOS-Idempotency-Key": delivery.idempotency_key,
        "X-AgentOS-Retry-Count": str(delivery.attempt_count),
        **(endpoint.headers or {}),
    }

    delivery.attempt_count += 1
    delivery.last_attempt_at = datetime.now(timezone.utc)
    delivery.request_body = payload_str

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(endpoint.url, content=payload_str, headers=headers)

        delivery.response_status = resp.status_code
        delivery.response_body = resp.text[:4096]

        if 200 <= resp.status_code < 300:
            delivery.status = "delivered"
            return True
        else:
            raise httpx.HTTPError(f"HTTP {resp.status_code}")

    except Exception as exc:
        delivery.error_message = str(exc)[:512]
        max_retries = len(RETRY_DELAYS) - 1
        if delivery.attempt_count > max_retries:
            delivery.status = "failed"
            logger.error(
                "Webhook delivery %s permanently failed after %d attempts",
                delivery.id, delivery.attempt_count,
            )
        else:
            delay = RETRY_DELAYS[min(delivery.attempt_count, len(RETRY_DELAYS) - 1)]
            delivery.status = "retrying"
            delivery.next_attempt_at = datetime.now(timezone.utc) + timedelta(seconds=delay)
        return False
