"""
Abstract base for all model provider adapters.
Every provider returns the same normalized shape.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Attachment:
    """A file attached to a run — injected into the provider request as content."""
    upload_id: str
    filename: str
    content_type: str
    category: str      # image | document | text
    storage_path: str


@dataclass
class ProviderRequest:
    model: str
    messages: list[dict[str, Any]]
    tools: list[dict[str, Any]] = field(default_factory=list)
    output_schema: dict[str, Any] | None = None
    temperature: float = 0.2
    max_tokens: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    stream: bool = False
    attachments: list[Attachment] = field(default_factory=list)


@dataclass
class TokenUsage:
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    cost_estimate: float = 0.0


@dataclass
class ProviderResponse:
    provider: str
    model: str
    status: str  # completed | error | refused | partial
    content: str
    structured_output: dict[str, Any] | None = None
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    usage: TokenUsage = field(default_factory=TokenUsage)
    raw_response_ref: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    finish_reason: str | None = None


class TransientProviderError(Exception):
    """Retryable provider error (5xx, timeout, rate limit with retry-after)."""
    retryable: bool = True

    def __init__(self, message: str, error_code: str | None = None):
        super().__init__(message)
        self.error_code = error_code


class PermanentProviderError(Exception):
    """Non-retryable provider error (bad key, bad request, safety refusal)."""
    retryable: bool = False

    def __init__(self, message: str, error_code: str | None = None):
        super().__init__(message)
        self.error_code = error_code


class ModelAdapter(ABC):
    """Base class for all AI model provider adapters."""

    provider_type: str = "base"

    @abstractmethod
    async def generate(self, request: ProviderRequest) -> ProviderResponse:
        """Execute a model generation request and return normalized response."""

    @abstractmethod
    async def health_check(self) -> bool:
        """Returns True if the provider is reachable and usable."""

    async def list_models(self) -> list[dict]:
        """
        Return available models from the provider API.
        Each dict has: model_name (str), display_name (str|None), context_window (int|None).
        Default: returns empty list (override in adapters that support it).
        """
        return []

    def _estimate_cost(self, usage: TokenUsage, model: str) -> float:
        """Override in subclasses with actual pricing data."""
        return 0.0
