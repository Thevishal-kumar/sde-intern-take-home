"""Groq ChatGroq initialization."""

from __future__ import annotations

from langchain_groq import ChatGroq

from .config import Settings


class LLMNotConfiguredError(RuntimeError):
    """Raised when GROQ_API_KEY is missing."""


def create_llm(settings: Settings) -> ChatGroq:
    """Initialize and return a ChatGroq LLM instance."""
    if not settings.groq_api_key:
        raise LLMNotConfiguredError(
            "GROQ_API_KEY is not configured. Set it in your environment or .env file."
        )
    return ChatGroq(
        api_key=settings.groq_api_key,
        model=settings.groq_model,
        temperature=settings.groq_temperature,
        timeout=settings.groq_timeout_seconds,
        max_retries=1,
    )
