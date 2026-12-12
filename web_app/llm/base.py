"""Provider-neutral types shared by every LLM backend."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

LLMErrorReason = Literal["unavailable", "timeout", "execution_failed", "empty_response"]


class LLMError(RuntimeError):
    """Any LLM backend failure, classified by ``reason`` so callers never need
    to know which provider produced it."""

    def __init__(self, message: str, *, reason: LLMErrorReason = "execution_failed"):
        super().__init__(message)
        self.reason = reason


@dataclass(frozen=True)
class LLMRequest:
    """One single-turn completion, described without reference to a provider.

    ``tier`` (``weak``/``medium``/``strong``) is resolved per provider by
    ``LLMConfig.model_for``; ``model`` overrides it with a provider-specific
    name. ``effort`` is a reasoning-effort hint that providers without such a
    control ignore. ``isolated`` asks for no project context: agentic
    backends run in an empty scratch directory without repository rules.
    """

    prompt: str
    system: str = ""
    tier: str = "medium"
    model: str | None = None
    effort: str | None = None
    max_tokens: int = 1024
    timeout_s: float = 120.0
    image_paths: tuple[Path, ...] = ()
    agent: str = "nabicat"
    isolated: bool = False


class LLMProvider(Protocol):
    name: str

    def complete(self, request: LLMRequest, model: str) -> str:
        """Return the response text for ``request`` using the resolved
        ``model`` (empty means the provider default), or raise ``LLMError``."""
        ...
