"""
Server-Sent Events manager — Redis pub/sub backed for cross-process delivery.

Why Redis?
  The Celery run-worker executes in a separate process from uvicorn.
  In-memory asyncio queues are process-local, so events published by the
  worker would never reach SSE subscribers in uvicorn.  Redis pub/sub is the
  standard fix: the worker publishes to a channel and every uvicorn worker
  that has a subscriber for that run_id receives the message.

Event wire format (published/consumed):
  JSON with at minimum: id, sequence, event_type, actor_type, actor_id,
  payload, created_at.  The SSE stream sends these as plain `data:` lines
  (no named `event:` prefix) so the browser EventSource.onmessage handler
  receives everything and dispatches by event_type inside the JSON.
"""
from __future__ import annotations

import asyncio
import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, AsyncGenerator

import redis.asyncio as aioredis

logger = logging.getLogger(__name__)

_CLOSE_SIGNAL = "__stream_close__"


def _channel(run_id: str) -> str:
    return f"sse:run:{run_id}"


def _redis_url() -> str:
    from app.config import settings
    return settings.REDIS_URL


# ── Public API ────────────────────────────────────────────────────────────────

async def broadcast(run_id: str, event_type: str, data: dict) -> None:
    """
    Publish a lightweight (non-DB-persisted) event — e.g. run.phase_changed.
    Gets a synthetic id/sequence so the frontend can deduplicate correctly.
    """
    payload: dict[str, Any] = {
        "id": str(uuid.uuid4()),
        "sequence": -1,
        "event_type": event_type,
        "actor_type": "service",
        "actor_id": "orchestrator",
        "payload": data,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    await _publish(run_id, payload)


async def broadcast_run_event(run_id: str, event_data: dict[str, Any]) -> None:
    """
    Publish a fully-formed RunEvent dict (from run_event_store.append_event).
    This preserves the DB id and sequence so the frontend can deduplicate.
    """
    await _publish(run_id, event_data)


async def close_run_stream(run_id: str) -> None:
    """Signal all SSE subscribers for this run to close."""
    await _publish(run_id, {"event_type": _CLOSE_SIGNAL})


async def subscribe(run_id: str) -> AsyncGenerator[str, None]:
    """
    Subscribe to Redis pub/sub and yield SSE-formatted strings.
    Each yielded string is a `data: {json}\n\n` line (no named event prefix).
    Yields `: keepalive\n\n` every ~1 second when idle.
    """
    try:
        r = aioredis.from_url(_redis_url(), decode_responses=True)
        pubsub = r.pubsub()
        await pubsub.subscribe(_channel(run_id))
    except Exception as exc:
        logger.error("SSE subscribe: could not connect to Redis: %s", exc)
        return

    try:
        while True:
            try:
                msg = await pubsub.get_message(
                    ignore_subscribe_messages=True,
                    timeout=1.0,
                )
            except Exception as exc:
                logger.debug("SSE pubsub get_message error: %s", exc)
                yield ": keepalive\n\n"
                continue

            if msg is None:
                yield ": keepalive\n\n"
                continue

            raw: str = msg.get("data", "")
            try:
                parsed = json.loads(raw)
            except (json.JSONDecodeError, TypeError):
                continue

            if parsed.get("event_type") == _CLOSE_SIGNAL:
                break

            yield f"data: {raw}\n\n"

    finally:
        try:
            await pubsub.unsubscribe(_channel(run_id))
            await pubsub.aclose()
            await r.aclose()
        except Exception:
            pass


# ── Internal ──────────────────────────────────────────────────────────────────

async def _publish(run_id: str, payload: dict[str, Any]) -> None:
    try:
        r = aioredis.from_url(_redis_url(), decode_responses=True)
        await r.publish(_channel(run_id), json.dumps(payload, default=str))
        await r.aclose()
    except Exception as exc:
        logger.warning("SSE _publish failed (non-fatal): %s", exc)
