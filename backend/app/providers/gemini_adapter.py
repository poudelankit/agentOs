"""
Google Gemini provider adapter.
Supports function calling, structured output, and multimodal attachments.
"""
from __future__ import annotations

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

    # ── Multimodal helper ────────────────────────────────────────────────────────

    def _build_attachment_parts(self, attachments: list[Attachment]) -> list:
        """Convert attachments to Gemini-compatible content parts."""
        parts: list = []
        for att in attachments:
            try:
                data = Path(att.storage_path).read_bytes()
                if att.category == "image":
                    try:
                        from io import BytesIO

                        from PIL import Image  # type: ignore[import]
                        parts.append(Image.open(BytesIO(data)))
                    except ImportError:
                        # PIL not available — fall back to inline data blob
                        parts.append({"mime_type": att.content_type, "data": data})
                elif att.category == "text":
                    text = data.decode("utf-8", errors="replace")
                    parts.append(f"\n\n=== Attached file: {att.filename} ===\n{text}")
                elif att.category == "document":
                    # Gemini supports PDF via inline data blob
                    parts.append({"mime_type": "application/pdf", "data": data})
            except Exception:
                pass
        return parts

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

        # Build attachment parts for the last user turn
        att_parts = self._build_attachment_parts(request.attachments)

        try:
            model = self._genai.GenerativeModel(
                model_name=request.model,
                system_instruction=system_instruction,
                generation_config=generation_config,
            )
            # Run in executor since google-generativeai is sync
            last_parts = [last_user_msg or ""] + att_parts if att_parts else [last_user_msg or ""]
            response = await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: model.generate_content(
                    history[:-1] + [{"role": "user", "parts": last_parts}]
                    if len(history) > 1
                    else last_parts,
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

    async def list_models(self) -> list[dict]:
        """Fetch Gemini models that support generateContent (i.e. chat/generation)."""
        import asyncio
        try:
            all_models = await asyncio.get_event_loop().run_in_executor(
                None, lambda: list(self._genai.list_models())
            )
            results = []
            for m in sorted(all_models, key=lambda x: x.name):
                # Only include models that can generate content
                supported = getattr(m, "supported_generation_methods", [])
                if "generateContent" not in supported:
                    continue
                # Strip "models/" prefix from the name
                model_id = m.name.replace("models/", "")
                display = getattr(m, "display_name", None) or model_id
                context = getattr(m, "input_token_limit", None)
                results.append({
                    "model_name": model_id,
                    "display_name": display,
                    "context_window": context,
                })
            return results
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
