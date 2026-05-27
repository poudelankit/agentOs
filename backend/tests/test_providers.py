"""
Tests for provider gateway circuit-breaker logic.
"""
from __future__ import annotations

import pytest
from unittest.mock import AsyncMock, patch, MagicMock

from app.providers.base import (
    ProviderRequest,
    ProviderResponse,
    TokenUsage,
    TransientProviderError,
    PermanentProviderError,
)


def make_request() -> ProviderRequest:
    return ProviderRequest(
        model="gpt-4o-mini",
        messages=[{"role": "user", "content": "hello"}],
        temperature=0.0,
    )


def make_response() -> ProviderResponse:
    return ProviderResponse(
        content='{"result": "ok"}',
        usage=TokenUsage(prompt_tokens=10, completion_tokens=20, total_tokens=30),
        model="gpt-4o-mini",
        raw={},
    )


class TestTransientPermanentErrors:
    def test_transient_is_retryable(self):
        err = TransientProviderError("rate limit hit", error_code="RATE_LIMIT")
        assert err.retryable is True
        assert err.error_code == "RATE_LIMIT"

    def test_permanent_is_not_retryable(self):
        err = PermanentProviderError("invalid api key", error_code="AUTH_ERROR")
        assert err.retryable is False

    def test_transient_str(self):
        err = TransientProviderError("timeout")
        assert "timeout" in str(err)


@pytest.mark.asyncio
async def test_openai_adapter_maps_rate_limit():
    """RateLimitError from OpenAI maps to TransientProviderError."""
    from app.providers.openai_adapter import OpenAIAdapter
    import openai

    adapter = OpenAIAdapter(api_key="sk-test", base_url=None)

    with patch.object(adapter, "_client") as mock_client:
        mock_client.chat.completions.create = AsyncMock(
            side_effect=openai.RateLimitError(
                "rate limited", response=MagicMock(status_code=429), body={}
            )
        )
        with pytest.raises(TransientProviderError):
            await adapter.generate(make_request())


@pytest.mark.asyncio
async def test_openai_adapter_maps_auth_error():
    """AuthenticationError from OpenAI maps to PermanentProviderError."""
    from app.providers.openai_adapter import OpenAIAdapter
    import openai

    adapter = OpenAIAdapter(api_key="sk-bad", base_url=None)

    with patch.object(adapter, "_client") as mock_client:
        mock_client.chat.completions.create = AsyncMock(
            side_effect=openai.AuthenticationError(
                "invalid key", response=MagicMock(status_code=401), body={}
            )
        )
        with pytest.raises(PermanentProviderError):
            await adapter.generate(make_request())


class TestCircuitBreakerStates:
    """Unit tests for the circuit breaker state transitions."""

    @pytest.mark.asyncio
    async def test_circuit_opens_after_threshold(self):
        """After N failures, circuit transitions to 'open'."""
        from app.providers.gateway import ProviderGateway
        from app.models.provider_health_state import ProviderHealthState

        gw = ProviderGateway.__new__(ProviderGateway)

        health = MagicMock(spec=ProviderHealthState)
        health.circuit_state = "closed"
        health.failure_count = 4

        mock_db = AsyncMock()

        # After 5th failure, circuit should open
        # _record_failure signature: (self, health, cb_policy, db, error)
        await gw._record_failure(
            health,
            {"failure_threshold": 5, "cooldown_seconds": 60},
            mock_db,
            "test error",
        )
        assert health.circuit_state == "open"
