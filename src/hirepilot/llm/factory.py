"""Factory to instantiate LLM providers based on configuration."""

from __future__ import annotations

from hirepilot.config import Settings, get_settings
from hirepilot.llm.base import LLMProvider
from hirepilot.llm.fallback import FallbackLLMProvider
from hirepilot.llm.gemini import GeminiProvider
from hirepilot.llm.groq import GroqProvider
from hirepilot.llm.mock import MockLLMProvider


def get_llm_provider(settings: Settings | None = None, use_mock: bool = False) -> LLMProvider:
    """Gemini first, then a lighter Gemini model, then Groq when a Groq key is set."""
    if use_mock:
        return MockLLMProvider()

    cfg = settings or get_settings()

    primary, lighter = (
        GeminiProvider(api_key=cfg.gemini_api_key, model=model, rpm_limit=cfg.gemini_rpm_limit)
        for model in (cfg.gemini_model, cfg.gemini_fallback_model)
    )
    chain = FallbackLLMProvider(primary=primary, fallback=lighter, max_retries=2)
    if not cfg.groq_api_key:
        return chain

    groq = GroqProvider(api_key=cfg.groq_api_key, model=cfg.groq_model, rpm_limit=cfg.groq_rpm_limit)
    return FallbackLLMProvider(primary=chain, fallback=groq, max_retries=1)
