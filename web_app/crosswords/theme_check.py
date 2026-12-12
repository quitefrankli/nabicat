"""LLM-backed sanity check that a user-supplied crossword theme
is a real, recognisable word or concept.

Kept separate from the word-bank so the format validator can be
tested without mocking HTTP.
"""
from __future__ import annotations

import logging

from web_app.config import ConfigManager
from web_app.crosswords.word_bank import InvalidThemeError
from web_app.llm import LLMError, LLMRequest, active_provider_name, complete
from web_app.logging_utils import log_event

_SYSTEM = (
    "You are a strict validator. You are given a single English word and must decide "
    "whether it is a real, recognisable word or common concept that a person in their "
    "20s would know. Reply with exactly one token: 'YES' or 'NO'. No explanation."
)


def is_real_word(theme: str, timeout_s: float | None = None) -> bool:
    """Ask the configured LLM whether ``theme`` is a real word. Returns True
    when the provider fails so a flaky backend never blocks the user.
    """
    config = ConfigManager()
    provider = active_provider_name()
    try:
        text = complete(LLMRequest(
            prompt=theme,
            system=_SYSTEM,
            tier=config.crosswords.llm_tier,
            max_tokens=config.crosswords.llm_theme_check_max_tokens,
            timeout_s=timeout_s or config.crosswords.llm_theme_check_timeout_s,
            agent="crosswords-theme",
        ))
    except LLMError as e:
        log_event(
            "crosswords", "crosswords.theme_check_failed_open",
            level=logging.WARNING, provider=provider, reason=e.reason,
            exc_info=e, error_type=type(e).__name__,
        )
        return True

    ok = text.upper().startswith("YES")
    log_event(
        "crosswords", "crosswords.theme_checked",
        provider=provider, theme_length=len(theme), accepted=ok,
    )
    return ok


def require_real_word(theme: str) -> None:
    """Raise InvalidThemeError when the configured provider rejects the theme."""
    config = ConfigManager()
    if config.debug_mode:
        log_event(
            "crosswords", "crosswords.theme_check_skipped",
            theme_length=len(theme), reason="debug_mode",
        )
        return

    if is_real_word(theme):
        return

    raise InvalidThemeError(
        f"'{theme}' doesn't look like a real word. Try a single common English word."
    )
