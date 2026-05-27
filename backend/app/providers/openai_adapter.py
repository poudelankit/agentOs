"""
OpenAI provider adapter (GPT-4o, o-series, etc.)
Supports function calling, structured output, and streaming.
"""
from __future__ import annotations

import json
import os
from typing import Any

import httpx

from app.providers.base import (
    ModelAdapter,
    PermanentProviderError,
    ProviderRequest,
    ProviderResponse,
    TokenUsage,
    TransientProviderError,
)

# Cost table (USD per 1M tokens) — update as pricing changes
COST_TABLE: dict[str, dict[str, float]] = {
    "gpt-4o": {"input": 2.50, "output": 10.00},
    "gpt-4o-mini": {"input": 0.15, "output": 0.60},
    "gpt-4-turbo": {"input": 10.00, "output": 30.00},
    "o1-mini": {"input": 3.00, "output": 12.00},
    "o1": {"input": 15.00, "output": 60.00},
    "o3-mini": {"input": 1.10, "output": 4.40},
}


class OpenAIAdapter(ModelAdapter):
    provider_type = "openai"

    def __init__(self, api_key: str, base_url: str | None = None):
        try:
            import openai
            self._client = openai.AsyncOpenAI(
                api_key=api_key,
                base_url=base_url or "https://api.openai.com/v1",
                http_client=httpx.AsyncClient(timeout=60.0),
            )
        except ImportError as exc:
            raise RuntimeError("openai package not installed") from exc
        self._openai = __import__("openai")

    async def generate(self, request: ProviderRequest) -> ProviderResponse:
        kwargs: dict[str, Any] = {
            "model": request.model,
            "messages": request.messages,
            "temperature": request.temperature,
        }
        if request.max_tokens:
            kwargs["max_tokens"] = request.max_tokens
        if request.tools:
            kwargs["tools"] = request.tools
            kwargs["tool_choice"] = "auto"
        if request.output_schema:
            kwargs["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": "structured_output",
                    "schema": request.output_schema,
                    "strict": True,
                },
            }

        try:
            resp = await self._client.chat.completions.create(**kwargs)
        except self._openai.RateLimitError as exc:
            raise TransientProviderError(str(exc), "rate_limit") from exc
        except self._openai.APITimeoutError as exc:
            raise TransientProviderError(str(exc), "timeout") from exc
        except self._openai.InternalServerError as exc:
            raise TransientProviderError(str(exc), "server_error") from exc
        except self._openai.AuthenticationError as exc:
            raise PermanentProviderError(str(exc), "auth_error") from exc
        except self._openai.BadRequestError as exc:
            raise PermanentProviderError(str(exc), "bad_request") from exc

        choice = resp.choices[0]
        content = choice.message.content or ""
        tool_calls = []
        if choice.message.tool_calls:
            tool_calls = [
                {
                    "id": tc.id,
                    "name": tc.function.name,
                    "arguments": json.loads(tc.function.arguments),
                }
                for tc in choice.message.tool_calls
            ]

        structured_output = None
        if request.output_schema and content:
            try:
                structured_output = json.loads(content)
            except json.JSONDecodeError:
                pass

        usage = TokenUsage(
            input_tokens=resp.usage.prompt_tokens if resp.usage else 0,
            output_tokens=resp.usage.completion_tokens if resp.usage else 0,
            total_tokens=resp.usage.total_tokens if resp.usage else 0,
        )
        usage.cost_estimate = self._estimate_cost(usage, request.model)

        return ProviderResponse(
            provider="openai",
            model=resp.model,
            status="completed",
            content=content,
            structured_output=structured_output,
            tool_calls=tool_calls,
            usage=usage,
            finish_reason=choice.finish_reason,
        )

    async def health_check(self) -> bool:
        try:
            await self._client.models.list()
            return True
        except Exception:
            return False

    def _estimate_cost(self, usage: TokenUsage, model: str) -> float:
        prices = COST_TABLE.get(model, {"input": 0.0, "output": 0.0})
        return (
            usage.input_tokens * prices["input"] / 1_000_000
            + usage.output_tokens * prices["output"] / 1_000_000
        )
