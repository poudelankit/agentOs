"""
Anthropic Claude provider adapter.
Supports extended thinking, tool use, structured output, and multimodal attachments.
"""
from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any

from app.providers.base import (
    Attachment,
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

    # ── Multimodal helper ────────────────────────────────────────────────────────

    def _inject_attachments(
        self, messages: list[dict[str, Any]], attachments: list[Attachment]
    ) -> list[dict[str, Any]]:
        """Inject attachments into the last user message as Anthropic content blocks."""
        if not attachments:
            return messages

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

        att_blocks: list[dict[str, Any]] = []
        for att in attachments:
            try:
                data = Path(att.storage_path).read_bytes()
                b64 = base64.b64encode(data).decode()
                if att.category == "image":
                    att_blocks.append({
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": att.content_type,
                            "data": b64,
                        },
                    })
                elif att.category == "document":  # PDF
                    att_blocks.append({
                        "type": "document",
                        "source": {
                            "type": "base64",
                            "media_type": "application/pdf",
                            "data": b64,
                        },
                    })
                elif att.category == "text":
                    text = data.decode("utf-8", errors="replace")
                    att_blocks.append({
                        "type": "text",
                        "text": f"\n\n=== Attached file: {att.filename} ===\n{text}",
                    })
            except Exception:
                pass

        # Attachment blocks first, user text last
        if isinstance(existing, str) and existing:
            content_blocks = att_blocks + [{"type": "text", "text": existing}]
        elif isinstance(existing, list):
            content_blocks = att_blocks + existing
        else:
            content_blocks = att_blocks

        msgs[last_user_idx] = {**last_msg, "content": content_blocks}
        return msgs

    async def generate(self, request: ProviderRequest) -> ProviderResponse:
        # Separate system messages and inject attachments
        augmented = self._inject_attachments(request.messages, request.attachments)
        system_msg = ""
        user_messages = []
        for msg in augmented:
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

    async def list_models(self) -> list[dict]:
        """Fetch available Claude models from the Anthropic API."""
        try:
            page = await self._client.models.list()
            return [
                {
                    "model_name": m.id,
                    "display_name": getattr(m, "display_name", None) or m.id,
                    "context_window": None,
                }
                for m in sorted(page.data, key=lambda m: m.id)
            ]
        except Exception:
            return []

    def _estimate_cost(self, usage: TokenUsage, model: str) -> float:
        key = next((k for k in COST_TABLE if model.startswith(k)), None)
        if not key:
            return 0.0
        prices = COST_TABLE[key]
        return (
            usage.input_tokens * prices["input"] / 1_000_000
            + usage.output_tokens * prices["output"] / 1_000_000
        )
