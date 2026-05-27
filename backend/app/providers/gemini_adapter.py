"""
Google Gemini provider adapter.
Supports function calling and structured output (JSON mode).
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
    "gemini-2.0-flash": {"input": 0.10, "output": 0.40},
    "gemini-2.5-pro": {"input": 1.25, "output": 10.00},
    "gemini-1.5-pro": {"input": 1.25, "output": 5.00},
    "gemini-1.5-flash": {"input": 0.075, "output": 0.30},
}


class GeminiAdapter(ModelAdapter):
    provider_type = "gemini"

    def __init__(self, api_key: str, base_url: str | None = None):
        try:
            import google.generativeai as genai
            genai.configure(api_key=api_key)
            self._genai = genai
        except ImportError as exc:
            raise RuntimeError("google-generativeai package not installed") from exc

    async def generate(self, request: ProviderRequest) -> ProviderResponse:
        import asyncio

        # Convert messages to Gemini format
        system_instruction = None
        history = []
        last_user_msg = ""

        for msg in request.messages:
            if msg["role"] == "system":
                system_instruction = msg["content"]
            elif msg["role"] == "user":
                last_user_msg = msg["content"]
                history.append({"role": "user", "parts": [msg["content"]]})
            elif msg["role"] == "assistant":
                history.append({"role": "model", "parts": [msg["content"]]})

        generation_config: dict[str, Any] = {
            "temperature": request.temperature,
        }
        if request.max_tokens:
            generation_config["max_output_tokens"] = request.max_tokens
        if request.output_schema:
            generation_config["response_mime_type"] = "application/json"

        try:
            model = self._genai.GenerativeModel(
                model_name=request.model,
                system_instruction=system_instruction,
                generation_config=generation_config,
            )
            # Run in executor since google-generativeai is sync
            response = await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: model.generate_content(
                    history[:-1] + [{"role": "user", "parts": [last_user_msg or ""]}]
                    if len(history) > 1
                    else last_user_msg or "",
                ),
            )
        except Exception as exc:
            error_str = str(exc).lower()
            if "quota" in error_str or "rate" in error_str:
                raise TransientProviderError(str(exc), "rate_limit") from exc
            if "api key" in error_str or "permission" in error_str:
                raise PermanentProviderError(str(exc), "auth_error") from exc
            raise TransientProviderError(str(exc), "unknown") from exc

        content = response.text or ""
        structured_output = None
        if request.output_schema and content:
            try:
                structured_output = json.loads(content)
            except json.JSONDecodeError:
                pass

        usage = TokenUsage(
            input_tokens=getattr(response.usage_metadata, "prompt_token_count", 0),
            output_tokens=getattr(response.usage_metadata, "candidates_token_count", 0),
        )
        usage.total_tokens = usage.input_tokens + usage.output_tokens
        usage.cost_estimate = self._estimate_cost(usage, request.model)

        return ProviderResponse(
            provider="gemini",
            model=request.model,
            status="completed",
            content=content,
            structured_output=structured_output,
            usage=usage,
        )

    async def health_check(self) -> bool:
        try:
            self._genai.list_models()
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
