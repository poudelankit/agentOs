"""
Anthropic Claude provider adapter.
Supports extended thinking, tool use, and structured output via JSON mode.
"""
from __future__ import annotations

import json
from typing import Any

from app.providers.base import (
    ModelAdapter,
    PermanentProviderError,
    ProviderRequest,
    ProviderResponse,
    TokenUsage,
    TransientProviderError,
)

COST_TABLE: dict[str, dict[str, float]] = {
    "claude-opus-4-7": {"input": 15.00, "output": 75.00},
    "claude-sonnet-4-6": {"input": 3.00, "output": 15.00},
    "claude-haiku-4-5": {"input": 0.80, "output": 4.00},
    "claude-opus-4-5": {"input": 15.00, "output": 75.00},
}


class AnthropicAdapter(ModelAdapter):
    provider_type = "anthropic"

    def __init__(self, api_key: str, base_url: str | None = None):
        try:
            import anthropic
            self._client = anthropic.AsyncAnthropic(
                api_key=api_key,
                base_url=base_url,
            )
            self._anthropic = anthropic
        except ImportError as exc:
            raise RuntimeError("anthropic package not installed") from exc

    async def generate(self, request: ProviderRequest) -> ProviderResponse:
        # Separate system messages
        system_msg = ""
        user_messages = []
        for msg in request.messages:
            if msg["role"] == "system":
                system_msg = msg["content"]
            else:
                user_messages.append(msg)

        # If output schema requested, append JSON instruction
        if request.output_schema and system_msg:
            system_msg += (
                "\n\nYou MUST respond with valid JSON only that conforms to this schema:\n"
                + json.dumps(request.output_schema, indent=2)
            )

        kwargs: dict[str, Any] = {
            "model": request.model,
            "messages": user_messages,
            "max_tokens": request.max_tokens or 8192,
            "temperature": request.temperature,
        }
        if system_msg:
            kwargs["system"] = system_msg
        if request.tools:
            kwargs["tools"] = request.tools

        try:
            resp = await self._client.messages.create(**kwargs)
        except self._anthropic.RateLimitError as exc:
            raise TransientProviderError(str(exc), "rate_limit") from exc
        except self._anthropic.APITimeoutError as exc:
            raise TransientProviderError(str(exc), "timeout") from exc
        except self._anthropic.InternalServerError as exc:
            raise TransientProviderError(str(exc), "server_error") from exc
        except self._anthropic.AuthenticationError as exc:
            raise PermanentProviderError(str(exc), "auth_error") from exc
        except self._anthropic.BadRequestError as exc:
            raise PermanentProviderError(str(exc), "bad_request") from exc

        content = ""
        tool_calls = []
        for block in resp.content:
            if block.type == "text":
                content += block.text
            elif block.type == "tool_use":
                tool_calls.append({
                    "id": block.id,
                    "name": block.name,
                    "arguments": block.input,
                })

        structured_output = None
        if request.output_schema and content:
            try:
                structured_output = json.loads(content)
            except json.JSONDecodeError:
                pass

        usage = TokenUsage(
            input_tokens=resp.usage.input_tokens,
            output_tokens=resp.usage.output_tokens,
            total_tokens=resp.usage.input_tokens + resp.usage.output_tokens,
        )
        usage.cost_estimate = self._estimate_cost(usage, request.model)

        return ProviderResponse(
            provider="anthropic",
            model=resp.model,
            status="completed",
            content=content,
            structured_output=structured_output,
            tool_calls=tool_calls,
            usage=usage,
            finish_reason=resp.stop_reason,
        )

    async def health_check(self) -> bool:
        try:
            await self._client.models.list()
            return True
        except Exception:
            return False

    def _estimate_cost(self, usage: TokenUsage, model: str) -> float:
        key = next((k for k in COST_TABLE if model.startswith(k)), None)
        if not key:
            return 0.0
        prices = COST_TABLE[key]
        return (
            usage.input_tokens * prices["input"] / 1_000_000
            + usage.output_tokens * prices["output"] / 1_000_000
        )
