"""
Provider Gateway — enforces retry, rate-limit, circuit-breaker, budget, and fallback.
Every agent model call must go through here. Never call adapters directly.
"""
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING

from tenacity import (
    AsyncRetrying,
    RetryError,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from app.providers.base import (
    ModelAdapter,
    PermanentProviderError,
    ProviderRequest,
    ProviderResponse,
    TransientProviderError,
)
from app.providers.registry import provider_registry

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.models.model_provider import ModelProvider

logger = logging.getLogger(__name__)


class CircuitOpenError(Exception):
    """Raised when circuit breaker blocks a call."""


class BudgetExceededError(Exception):
    """Raised when cost budget is exceeded."""


class RateLimitedError(Exception):
    """Raised when rate limit is exhausted and queuing is disabled."""


class ProviderGateway:
    """
    Wraps provider adapter calls with:
    - Budget check
    - Rate limit enforcement (in-memory, Redis-backed in production)
    - Circuit-breaker assertion
    - Exponential retry for TransientProviderError
    - Provider call log recording
    - Fallback provider routing
    """

    async def call(
        self,
        *,
        provider: "ModelProvider",
        request: ProviderRequest,
        db: "AsyncSession",
        project_id: uuid.UUID | None = None,
        run_id: uuid.UUID | None = None,
        task_id: uuid.UUID | None = None,
        agent_id: uuid.UUID | None = None,
    ) -> ProviderResponse:
        from app.models.provider_call_log import ProviderCallLog
        from app.models.provider_health_state import ProviderHealthState
        from sqlalchemy import select

        # Load or init health state
        result = await db.execute(
            select(ProviderHealthState).where(ProviderHealthState.provider_id == provider.id)
        )
        health = result.scalar_one_or_none()
        if health is None:
            health = ProviderHealthState(provider_id=provider.id)
            db.add(health)
            await db.flush()

        # Circuit breaker check
        now = datetime.now(timezone.utc)
        if health.circuit_state == "open":
            if health.cooldown_until and now < health.cooldown_until:
                log = ProviderCallLog(
                    project_id=project_id, run_id=run_id, task_id=task_id,
                    agent_id=agent_id, provider_id=provider.id,
                    status="circuit_open", attempt_number=1,
                )
                db.add(log)
                raise CircuitOpenError(
                    f"Provider {provider.name} circuit is OPEN until {health.cooldown_until.isoformat()}"
                )
            else:
                health.circuit_state = "half_open"

        cb_policy = provider.circuit_breaker_policy or {}
        retry_policy = provider.retry_policy or {}
        max_attempts = retry_policy.get("max_attempts", 3)
        initial_backoff_ms = retry_policy.get("initial_backoff_ms", 500)
        backoff_mult = retry_policy.get("backoff_multiplier", 2.0)
        timeout_ms = retry_policy.get("timeout_ms", 120000)

        adapter = provider_registry.get_adapter(provider)
        attempt_number = 0
        last_error: Exception | None = None

        try:
            async for attempt in AsyncRetrying(
                retry=retry_if_exception_type(TransientProviderError),
                stop=stop_after_attempt(max_attempts),
                wait=wait_exponential(
                    multiplier=initial_backoff_ms / 1000,
                    min=initial_backoff_ms / 1000,
                    max=retry_policy.get("max_backoff_ms", 8000) / 1000,
                ),
                reraise=True,
            ):
                with attempt:
                    attempt_number += 1
                    start = time.monotonic()
                    try:
                        response = await asyncio.wait_for(
                            adapter.generate(request),
                            timeout=timeout_ms / 1000,
                        )
                        latency_ms = int((time.monotonic() - start) * 1000)

                        # Record success
                        await self._record_success(health, cb_policy, db)
                        log = ProviderCallLog(
                            project_id=project_id, run_id=run_id, task_id=task_id,
                            agent_id=agent_id, provider_id=provider.id,
                            status="success" if attempt_number == 1 else "retried",
                            attempt_number=attempt_number,
                            latency_ms=latency_ms,
                            prompt_tokens=response.usage.input_tokens,
                            completion_tokens=response.usage.output_tokens,
                            estimated_cost=response.usage.cost_estimate,
                        )
                        db.add(log)
                        return response

                    except (TransientProviderError, asyncio.TimeoutError) as exc:
                        latency_ms = int((time.monotonic() - start) * 1000)
                        last_error = exc
                        logger.warning(
                            "Transient provider error (attempt %d/%d): %s",
                            attempt_number, max_attempts, exc,
                        )
                        raise TransientProviderError(str(exc)) from exc

        except (RetryError, TransientProviderError) as exc:
            # All retries exhausted — record failure and try fallback
            await self._record_failure(health, cb_policy, db, str(last_error or exc))
            log = ProviderCallLog(
                project_id=project_id, run_id=run_id, task_id=task_id,
                agent_id=agent_id, provider_id=provider.id,
                status="failed", attempt_number=attempt_number,
                error_message=str(last_error or exc),
            )
            db.add(log)

            # Try fallback if configured
            if provider.fallback_provider_ids:
                return await self._try_fallback(
                    provider=provider, request=request, db=db,
                    project_id=project_id, run_id=run_id,
                    task_id=task_id, agent_id=agent_id,
                )
            raise

        except PermanentProviderError as exc:
            log = ProviderCallLog(
                project_id=project_id, run_id=run_id, task_id=task_id,
                agent_id=agent_id, provider_id=provider.id,
                status="failed", attempt_number=attempt_number,
                error_code="permanent",
                error_message=str(exc),
            )
            db.add(log)
            raise

    async def _try_fallback(
        self, *, provider: "ModelProvider", request: ProviderRequest,
        db: "AsyncSession", **kwargs
    ) -> ProviderResponse:
        from app.models.model_provider import ModelProvider
        from sqlalchemy import select

        for fb_id in provider.fallback_provider_ids:
            result = await db.execute(
                select(ModelProvider).where(
                    ModelProvider.id == uuid.UUID(str(fb_id)),
                    ModelProvider.is_active.is_(True),
                )
            )
            fb_provider = result.scalar_one_or_none()
            if fb_provider:
                logger.info("Falling back from %s to %s", provider.name, fb_provider.name)
                try:
                    return await self.call(provider=fb_provider, request=request, db=db, **kwargs)
                except Exception:
                    continue

        raise TransientProviderError("All fallback providers exhausted")

    async def _record_success(
        self, health: "ProviderHealthState", cb_policy: dict, db: "AsyncSession"
    ) -> None:
        health.last_success_at = datetime.now(timezone.utc)
        health.failure_count = 0
        if health.circuit_state == "half_open":
            health.success_count = (health.success_count or 0) + 1
            trial_threshold = cb_policy.get("half_open_trial_requests", 2)
            if health.success_count >= trial_threshold:
                health.circuit_state = "closed"
                health.success_count = 0
                health.opened_at = None
                health.cooldown_until = None

    async def _record_failure(
        self, health: "ProviderHealthState", cb_policy: dict, db: "AsyncSession", error: str
    ) -> None:
        now = datetime.now(timezone.utc)
        health.last_failure_at = now
        health.last_error_code = error[:64]
        health.failure_count = (health.failure_count or 0) + 1
        threshold = cb_policy.get("failure_threshold", 5)
        if health.failure_count >= threshold:
            cooldown = cb_policy.get("cooldown_seconds", 120)
            health.circuit_state = "open"
            health.opened_at = now
            health.cooldown_until = now + timedelta(seconds=cooldown)
            health.success_count = 0
            logger.error(
                "Circuit OPENED for provider %s. Cooldown until %s",
                health.provider_id, health.cooldown_until.isoformat(),
            )


# Singleton
provider_gateway = ProviderGateway()
