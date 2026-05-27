"""
Durable run event store.
Every orchestration step writes here first; SSE and webhooks read from here.

After every append_event, the event is also published to Redis so SSE
subscribers in uvicorn receive it in real-time — even when the writer is a
Celery worker running in a separate OS process.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.run_event import RunEvent


async def append_event(
    *,
    db: AsyncSession,
    project_id: uuid.UUID,
    run_id: uuid.UUID,
    event_type: str,
    actor_type: str,
    actor_id: str,
    payload: dict[str, Any] | None = None,
    task_id: uuid.UUID | None = None,
) -> RunEvent:
    """
    Append a new run event with the next monotonic sequence number.
    Also broadcasts to Redis so SSE subscribers receive it immediately.
    """
    # Get next sequence
    result = await db.execute(
        select(func.coalesce(func.max(RunEvent.sequence), 0)).where(
            RunEvent.run_id == run_id
        )
    )
    next_seq = (result.scalar_one() or 0) + 1

    event = RunEvent(
        project_id=project_id,
        run_id=run_id,
        task_id=task_id,
        sequence=next_seq,
        event_type=event_type,
        actor_type=actor_type,
        actor_id=actor_id,
        payload=payload or {},
    )
    db.add(event)
    await db.flush()

    # Broadcast to SSE subscribers via Redis (cross-process safe).
    # created_at uses server_default so it won't be populated yet — use Python now().
    from app.events.sse_manager import broadcast_run_event
    await broadcast_run_event(
        run_id=str(run_id),
        event_data={
            "id": str(event.id),
            "sequence": event.sequence,
            "event_type": event.event_type,
            "actor_type": event.actor_type,
            "actor_id": event.actor_id,
            "payload": event.payload,
            "created_at": datetime.now(timezone.utc).isoformat(),
        },
    )

    return event


async def get_events(
    *,
    db: AsyncSession,
    run_id: uuid.UUID,
    after_sequence: int = 0,
    limit: int = 500,
) -> list[RunEvent]:
    result = await db.execute(
        select(RunEvent)
        .where(RunEvent.run_id == run_id, RunEvent.sequence > after_sequence)
        .order_by(RunEvent.sequence)
        .limit(limit)
    )
    return list(result.scalars().all())
