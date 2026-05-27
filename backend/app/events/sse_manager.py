"""
Server-Sent Events manager.
Keeps active SSE connections per run and broadcasts new events.
"""
from __future__ import annotations

import asyncio
import json
import logging
from collections import defaultdict
from typing import AsyncGenerator

logger = logging.getLogger(__name__)

# run_id -> list of asyncio.Queue
_subscriptions: dict[str, list[asyncio.Queue]] = defaultdict(list)


async def subscribe(run_id: str) -> AsyncGenerator[str, None]:
    """Yield SSE-formatted strings for a specific run."""
    queue: asyncio.Queue = asyncio.Queue(maxsize=200)
    _subscriptions[run_id].append(queue)
    logger.debug("SSE subscriber added for run %s. Total: %d", run_id, len(_subscriptions[run_id]))
    try:
        while True:
            try:
                event_data = await asyncio.wait_for(queue.get(), timeout=30.0)
                if event_data is None:  # Sentinel to close stream
                    break
                yield event_data
            except asyncio.TimeoutError:
                # Send keepalive comment
                yield ": keepalive\n\n"
    finally:
        _subscriptions[run_id].remove(queue)
        if not _subscriptions[run_id]:
            del _subscriptions[run_id]


async def broadcast(run_id: str, event_type: str, data: dict) -> None:
    """Push an event to all SSE subscribers for the given run."""
    formatted = f"event: {event_type}\ndata: {json.dumps(data)}\n\n"
    subscribers = _subscriptions.get(run_id, [])
    for queue in subscribers:
        try:
            queue.put_nowait(formatted)
        except asyncio.QueueFull:
            logger.warning("SSE queue full for run %s, dropping event %s", run_id, event_type)


async def close_run_stream(run_id: str) -> None:
    """Send sentinel to all subscribers to close the stream."""
    for queue in _subscriptions.get(run_id, []):
        queue.put_nowait(None)
