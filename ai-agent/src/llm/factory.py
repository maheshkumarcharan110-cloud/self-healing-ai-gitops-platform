"""LLM provider factory."""

from __future__ import annotations

import logging

from src.config import AgentSettings
from src.llm.base import LLMError, LLMProvider
from src.llm.openai_compatible import OpenAICompatibleProvider

logger = logging.getLogger("agent.llm")


def build_llm(settings: AgentSettings) -> LLMProvider | None:
    if not settings.llm_enabled:
        logger.info("LLM not configured; using deterministic rules")
        return None
    if settings.llm_provider != "openai-compatible":
        logger.warning(
            "unknown LLM provider; falling back to rules", extra={"provider": settings.llm_provider}
        )
        return None
    try:
        return OpenAICompatibleProvider(settings)
    except LLMError:
        logger.warning("LLM configuration invalid; falling back to rules", exc_info=True)
        return None
