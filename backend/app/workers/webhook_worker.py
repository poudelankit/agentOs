"""Webhook delivery worker — processes pending and retrying deliveries."""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="app.workers.webhook_worker.process_pending_deliveries")
def process_pending_deliveries():
    asyncio.run(_process_deliveries())


async def _process_deliveries():
    from sqlalchemy import select
    from app.database import AsyncSessionLocal
    from app.models.webhook_delivery import WebhookDelivery
    from app.events.webhook_dispatcher import attempt_delivery

    now = datetime.now(timezone.utc)
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(WebhookDelivery).where(
                WebhookDelivery.status.in_(["pending", "retrying"]),
                WebhookDelivery.next_attempt_at <= now,
            ).limit(100)
        )
        deliveries = result.scalars().all()

        for delivery in deliveries:
            try:
                success = await attempt_delivery(db=db, delivery_id=delivery.id)
                logger.info("Webhook delivery %s: %s", delivery.id, "ok" if success else "failed")
            except Exception as exc:
                logger.error("Webhook delivery %s exception: %s", delivery.id, exc)

        await db.commit()


@celery_app.task(name="app.workers.webhook_worker.deliver_single")
def deliver_single(delivery_id: str):
    asyncio.run(_deliver_one(delivery_id))


async def _deliver_one(delivery_id: str):
    import uuid
    from app.database import AsyncSessionLocal
    from app.events.webhook_dispatcher import attempt_delivery

    async with AsyncSessionLocal() as db:
        await attempt_delivery(db=db, delivery_id=uuid.UUID(delivery_id))
        await db.commit()
