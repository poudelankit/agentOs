"""
HITL SLA timeout worker.
Scans for expired wait states and applies configured timeout actions.
Every timeout creates a run_event and audit_log entry.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(bind=True, name="app.workers.timeout_worker.process_expired_hitl_requests")
def process_expired_hitl_requests(self):
    """Process all expired HITL requests."""
    asyncio.run(_process_expired_hitl())


async def _process_expired_hitl():
    from sqlalchemy import select
    from app.database import AsyncSessionLocal
    from app.models.hitl_request import HitlRequest
    from app.models.run_event import RunEvent
    from app.models.audit_log import AuditLog
    from app.events.run_event_store import append_event

    now = datetime.now(timezone.utc)

    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(HitlRequest).where(
                HitlRequest.status == "pending",
                HitlRequest.expires_at <= now,
            )
        )
        expired = result.scalars().all()

        for req in expired:
            logger.warning(
                "HITL request %s expired. Action: %s", req.id, req.timeout_action
            )
            req.status = "expired"

            action = req.timeout_action or "escalate_to_owner"

            # Write run event
            await append_event(
                db=db,
                project_id=req.project_id,
                run_id=req.run_id,
                event_type="hitl_timeout_triggered",
                actor_type="service",
                actor_id="timeout_worker",
                payload={
                    "hitl_request_id": str(req.id),
                    "request_type": req.request_type,
                    "timeout_action": action,
                    "expired_at": now.isoformat(),
                },
                task_id=req.task_id,
            )

            # Write audit log
            audit = AuditLog(
                project_id=req.project_id,
                run_id=req.run_id,
                actor_type="service",
                actor_id="timeout_worker",
                action="hitl_timeout_triggered",
                resource_type="hitl_request",
                resource_id=str(req.id),
                details={"timeout_action": action, "expired_at": now.isoformat()},
            )
            db.add(audit)

            # Apply action
            if action == "auto_reject":
                await _auto_reject_task(db, req)
            elif action == "pause_run":
                await _pause_run(db, req)
            elif action in ("escalate_to_owner", "fallback_to_super_agent"):
                await _escalate(db, req, action)

        await db.commit()
        logger.info("Processed %d expired HITL requests", len(expired))


async def _auto_reject_task(db, req):
    from sqlalchemy import select
    from app.models.task import Task
    if req.task_id:
        result = await db.execute(select(Task).where(Task.id == req.task_id))
        task = result.scalar_one_or_none()
        if task:
            task.status = "rejected"
            from datetime import datetime, timezone
            task.timed_out_at = datetime.now(timezone.utc)


async def _pause_run(db, req):
    from sqlalchemy import select
    from app.models.run import Run
    result = await db.execute(select(Run).where(Run.id == req.run_id))
    run = result.scalar_one_or_none()
    if run and run.status not in ("completed", "failed", "cancelled"):
        run.status = "paused_by_human"


async def _escalate(db, req, action):
    logger.info(
        "Escalating HITL request %s (action=%s). Target: %s",
        req.id, action, req.timeout_action,
    )
    # In production: send email/Slack/webhook notification to project owner
    # For now: just log it
