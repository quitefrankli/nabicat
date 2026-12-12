"""Single entry point for LLM completions.

Callers describe what they need with ``LLMRequest`` and call ``complete``;
the configured provider (``LLMConfig.api_source``) decides how it is served.
No caller should import a specific provider.
"""
from __future__ import annotations

from web_app.config import ConfigManager
from web_app.llm.base import LLMError, LLMProvider, LLMRequest
from web_app.llm.providers import PROVIDERS

__all__ = ["LLMError", "LLMProvider", "LLMRequest", "complete", "active_provider_name"]


def active_provider_name() -> str:
    return ConfigManager().llm.api_source


def _provider(name: str) -> LLMProvider:
    try:
        return PROVIDERS[name]
    except KeyError:
        raise LLMError(f"Unknown LLM provider {name!r}", reason="unavailable") from None


def complete(request: LLMRequest) -> str:
    """Run ``request`` on the configured provider and return non-empty text."""
    config = ConfigManager().llm
    provider = _provider(config.api_source)
    model = request.model or config.model_for(request.tier)
    text = provider.complete(request, model).strip()
    if not text:
        raise LLMError(f"{provider.name} returned an empty response", reason="empty_response")
    return text
