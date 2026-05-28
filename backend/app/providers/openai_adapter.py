"""
OpenAI provider adapter (GPT-4o, o-series, etc.)
Supports function calling, structured output, streaming, and multimodal attachments.
"""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path
from typing import Any

import httpx

from app.providers.base import (
    Attachment,
    ImageGenerationRequest,
    ImageGenerationResponse,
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

    def __init__(
        self,
        api_key: str,
        base_url: str | None = None,
        supports_json_schema: bool = True,
    ):
        """
        :param api_key: Provider API key.
        :param base_url: Override the default OpenAI endpoint (DeepSeek, local, …).
        :param supports_json_schema: Set False for providers that only support
            ``response_format={"type":"json_object"}`` and reject the newer
            ``json_schema`` structured-output type (e.g. DeepSeek, most local
            models).  When False the adapter falls back to ``json_object`` and
            parses the JSON content client-side.
        """
        try:
            import openai
            effective_base = base_url or "https://api.openai.com/v1"
            # Guard: never pass an empty string — the openai client treats ""
            # as "no key provided" and then raises a confusing error that
            # mentions OPENAI_API_KEY even for non-OpenAI providers.
            if not api_key:
                raise ValueError(
                    f"api_key must not be empty (base_url={effective_base!r}). "
                    "Check the provider's secret_ref value."
                )
            self._client = openai.AsyncOpenAI(
                api_key=api_key,
                base_url=effective_base,
                http_client=httpx.AsyncClient(timeout=120.0),
            )
        except ImportError as exc:
            raise RuntimeError("openai package not installed") from exc
        self._openai = __import__("openai")
        self._supports_json_schema = supports_json_schema

    # ── Multimodal helper ────────────────────────────────────────────────────────

    def _inject_attachments(
        self, messages: list[dict[str, Any]], attachments: list[Attachment]
    ) -> list[dict[str, Any]]:
        """Inject file attachments into the last user message as content blocks."""
        if not attachments:
            return messages

        # Find last user message
        last_user_idx: int | None = None
        for i in range(len(messages) - 1, -1, -1):
            if messages[i].get("role") == "user":
                last_user_idx = i
                break
        if last_user_idx is None:
            return messages

        msgs = [dict(m) for m in messages]
        last_msg = msgs[last_user_idx]
        existing = last_msg.get("content", "")

        # Normalise existing content to a list of blocks
        if isinstance(existing, str):
            blocks: list[dict[str, Any]] = [{"type": "text", "text": existing}] if existing else []
        else:
            blocks = list(existing)  # already a list

        for att in attachments:
            try:
                data = Path(att.storage_path).read_bytes()
                if att.category == "image":
                    b64 = base64.b64encode(data).decode()
                    blocks.append({
                        "type": "image_url",
                        "image_url": {"url": f"data:{att.content_type};base64,{b64}"},
                    })
                elif att.category == "text":
                    text = data.decode("utf-8", errors="replace")
                    blocks.append({
                        "type": "text",
                        "text": f"\n\n=== Attached file: {att.filename} ===\n{text}",
                    })
                elif att.category == "document":
                    # OpenAI chat API doesn't support PDF base64 inline — add a text note
                    blocks.append({
                        "type": "text",
                        "text": (
                            f"\n\n[PDF attached: {att.filename} ({len(data):,} bytes). "
                            "Note: PDF binary cannot be inlined for OpenAI — consider "
                            "extracting text before sending.]"
                        ),
                    })
            except Exception:
                pass  # Skip unreadable attachments

        msgs[last_user_idx] = {**last_msg, "content": blocks}
        return msgs

    async def generate(self, request: ProviderRequest) -> ProviderResponse:
        kwargs: dict[str, Any] = {
            "model": request.model,
            "messages": self._inject_attachments(request.messages, request.attachments),
            "temperature": request.temperature,
        }
        if request.max_tokens:
            kwargs["max_tokens"] = request.max_tokens
        if request.tools:
            kwargs["tools"] = request.tools
            kwargs["tool_choice"] = "auto"
        if request.output_schema:
            if self._supports_json_schema:
                # Full structured-output mode — OpenAI validates schema server-side.
                kwargs["response_format"] = {
                    "type": "json_schema",
                    "json_schema": {
                        "name": "structured_output",
                        "schema": request.output_schema,
                        "strict": True,
                    },
                }
            else:
                # Fallback for providers that support json_object but not
                # json_schema (e.g. DeepSeek, most local models).  The model
                # must still return valid JSON; we parse it client-side below.
                kwargs["response_format"] = {"type": "json_object"}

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

    async def generate_image(
        self, request: ImageGenerationRequest
    ) -> ImageGenerationResponse:
        """Generate an image using DALL-E 3 (or dall-e-2)."""
        import httpx as _httpx

        # DALL-E 3 only supports n=1; DALL-E 2 supports up to 10
        try:
            resp = await self._client.images.generate(
                model=request.model,
                prompt=request.prompt,
                size=request.size,
                quality=request.quality if request.model == "dall-e-3" else "standard",
                n=1,
                response_format="b64_json",   # get bytes back directly, avoids URL expiry
            )
        except self._openai.RateLimitError as exc:
            raise TransientProviderError(str(exc), "rate_limit") from exc
        except self._openai.APITimeoutError as exc:
            raise TransientProviderError(str(exc), "timeout") from exc
        except self._openai.BadRequestError as exc:
            raise PermanentProviderError(str(exc), "bad_request") from exc

        img_data = resp.data[0]
        b64 = img_data.b64_json or ""
        revised = getattr(img_data, "revised_prompt", None)

        raw_bytes = base64.b64decode(b64) if b64 else None

        return ImageGenerationResponse(
            provider="openai",
            model=request.model,
            status="completed" if raw_bytes else "error",
            image_b64=b64,
            image_bytes=raw_bytes,
            content_type="image/png",
            revised_prompt=revised,
        )

    async def health_check(self) -> bool:
        try:
            await self._client.models.list()
            return True
        except Exception:
            return False

    async def list_models(self) -> list[dict]:
        """Fetch models from the OpenAI (or compatible) API, filter to chat-capable ones."""
        # Prefixes that indicate chat / reasoning models worth showing
        CHAT_PREFIXES = ("gpt-", "o1", "o3", "chatgpt-", "deepseek-")
        # Prefixes to skip even if they match above (embeddings, tts, images, etc.)
        SKIP_PREFIXES = (
            "text-embedding", "text-moderation", "text-search",
            "whisper", "tts", "dall-e", "davinci", "babbage", "ada", "curie",
        )
        try:
            page = await self._client.models.list()
            models = sorted(page.data, key=lambda m: m.id)
            results = []
            for m in models:
                mid = m.id.lower()
                if any(mid.startswith(s) for s in SKIP_PREFIXES):
                    continue
                # Include if it looks like a chat model, or if the list is small
                # (local/DeepSeek providers may have unconventional names)
                if any(mid.startswith(p) for p in CHAT_PREFIXES) or len(models) <= 20:
                    results.append({"model_name": m.id, "display_name": None, "context_window": None})
            return results
        except Exception:
            return []

    def _estimate_cost(self, usage: TokenUsage, model: str) -> float:
        prices = COST_TABLE.get(model, {"input": 0.0, "output": 0.0})
        return (
            usage.input_tokens * prices["input"] / 1_000_000
            + usage.output_tokens * prices["output"] / 1_000_000
        )
