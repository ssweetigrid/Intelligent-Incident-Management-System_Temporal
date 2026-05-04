"""
config/ai_client.py
-------------------
Builds the LangChain ChatGoogleGenerativeAI client.
Supports BOTH authentication paths:
  • GEMINI_API_KEY  → simplest, just set in .env
  • sweeti.json     → set GOOGLE_APPLICATION_CREDENTIALS=./sweeti.json
"""

from __future__ import annotations

from functools import lru_cache

from langchain_google_genai import ChatGoogleGenerativeAI

from config.settings import settings


def _resolve_model_name() -> str:
    """Resolve configured model name into the format expected by LangChain."""
    configured = settings.GEMINI_MODEL.strip().removeprefix("models/")
    return configured or "gemini-2.0-flash"


def get_model_candidates() -> list[str]:
    """Preferred model first, then optional fallbacks from env."""
    primary = _resolve_model_name()
    fallbacks = [
        model.strip().removeprefix("models/")
        for model in settings.GEMINI_FALLBACK_MODELS.split(",")
        if model.strip()
    ]
    ordered = [primary] + [candidate for candidate in fallbacks if candidate != primary]
    return ordered


@lru_cache
def get_llm(temperature: float = 0.2) -> ChatGoogleGenerativeAI:
    """Return a cached LangChain LLM instance."""
    kwargs: dict = {
        "model": _resolve_model_name(),
        "temperature": temperature,
        # Keep provider retries low; Temporal handles workflow-level retries.
        "max_retries": 1,
    }

    if settings.use_service_account:
        # GCP service account (sweeti.json) – credentials picked up automatically
        # from GOOGLE_APPLICATION_CREDENTIALS env var
        kwargs["project"] = settings.GCP_PROJECT_ID
    else:
        # Simple Gemini API key
        kwargs["google_api_key"] = settings.GEMINI_API_KEY

    return ChatGoogleGenerativeAI(**kwargs)
