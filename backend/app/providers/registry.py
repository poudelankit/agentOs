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

    def _build_adapter(self, provider: "ModelProvider") -> ModelAdapter:
        api_key = os.environ.get(provider.secret_ref, "")
        base_url = provider.base_url or None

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
                # Local models (Ollama, vLLM) expose OpenAI-compatible API
                return OpenAIAdapter(api_key=api_key or "local", base_url=base_url)
            case "deepseek":
                from app.providers.openai_adapter import OpenAIAdapter
                # DeepSeek exposes an OpenAI-compatible API
                return OpenAIAdapter(
                    api_key=api_key,
                    base_url=base_url or "https://api.deepseek.com/v1",
                )
            case _:
                raise ValueError(f"Unsupported provider type: {provider.provider_type}")


# Global singleton
provider_registry = ProviderRegistry()
