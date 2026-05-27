"""
Provider registry — resolves ModelProvider DB records to live adapter instances.
Caches adapters and handles circuit-breaker state.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from app.providers.base import ModelAdapter, TransientProviderError

if TYPE_CHECKING:
    from app.models.model_provider import ModelProvider


class ProviderRegistry:
    """Singleton that caches adapter instances and tracks circuit-breaker state."""

    def __init__(self) -> None:
        self._adapters: dict[str, ModelAdapter] = {}

    def get_adapter(self, provider: "ModelProvider") -> ModelAdapter:
        cache_key = str(provider.id)
        if cache_key in self._adapters:
            return self._adapters[cache_key]

        adapter = self._build_adapter(provider)
        self._adapters[cache_key] = adapter
        return adapter

    def invalidate(self, provider_id: str) -> None:
        self._adapters.pop(provider_id, None)

    @staticmethod
    def _resolve_api_key(secret_ref: str | None) -> str:
        """
        Resolve a provider's secret_ref to an actual API key value.

        Resolution order:
        1. ``env:VAR_NAME``  — explicit env-var reference; reads VAR_NAME from
           the environment and returns it (empty string if unset).
        2. Anything else     — first try as an env-var name for backward
           compatibility (older records stored bare var names like
           ``DEEPSEEK_API_KEY``).  If the env var exists, return its value.
           Otherwise treat the value itself as the literal API key — this is
           the primary path for keys entered directly in the UI (``sk-...``).
        """
        if not secret_ref:
            return ""
        if secret_ref.startswith("env:"):
            return os.environ.get(secret_ref[4:], "")
        # Backward-compat: bare env-var name (all-caps + underscores)
        env_val = os.environ.get(secret_ref, "")
        if env_val:
            return env_val
        # Literal API key stored directly in the DB
        return secret_ref

    def _build_adapter(self, provider: "ModelProvider") -> ModelAdapter:
        api_key = self._resolve_api_key(provider.secret_ref)
        base_url = provider.base_url or None

        # Providers that work without a real API key (local inference servers).
        _keyless_types = {"local"}

        # Fail early with a clear, actionable message before any adapter
        # constructor sees an empty string and emits a misleading OpenAI error.
        if not api_key and provider.provider_type not in _keyless_types:
            raise ValueError(
                f"No API key found for provider '{provider.name}' "
                f"(type={provider.provider_type!r}). "
                f"Ensure the key is stored in secret_ref or set the "
                f"'{provider.secret_ref}' environment variable."
            )

        match provider.provider_type:
            case "openai":
                from app.providers.openai_adapter import OpenAIAdapter
                return OpenAIAdapter(api_key=api_key, base_url=base_url)
            case "anthropic":
                from app.providers.anthropic_adapter import AnthropicAdapter
                return AnthropicAdapter(api_key=api_key, base_url=base_url)
            case "gemini":
                from app.providers.gemini_adapter import GeminiAdapter
                return GeminiAdapter(api_key=api_key, base_url=base_url)
            case "local":
                from app.providers.openai_adapter import OpenAIAdapter
                # Local models (Ollama, vLLM) expose an OpenAI-compatible API
                # but rarely support the json_schema response_format type.
                return OpenAIAdapter(
                    api_key=api_key or "local",
                    base_url=base_url,
                    supports_json_schema=False,
                )
            case "deepseek":
                from app.providers.openai_adapter import OpenAIAdapter
                # DeepSeek uses an OpenAI-compatible API but only supports
                # response_format={"type":"json_object"}, not "json_schema".
                return OpenAIAdapter(
                    api_key=api_key,
                    base_url=base_url or "https://api.deepseek.com/v1",
                    supports_json_schema=False,
                )
            case _:
                raise ValueError(f"Unsupported provider type: {provider.provider_type}")


# Global singleton
provider_registry = ProviderRegistry()
