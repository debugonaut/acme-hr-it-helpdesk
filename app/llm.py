"""LLM and embedding factories (OpenAI/OpenAI-compatible or Google Gemini)."""
from __future__ import annotations

from typing import Any

from langchain_openai import ChatOpenAI, OpenAIEmbeddings

from app.config import Settings


def build_chat_model(settings: Settings, **overrides: Any) -> Any:
    if settings.resolved_llm_provider == "gemini":
        from langchain_google_genai import ChatGoogleGenerativeAI

        kwargs: dict[str, Any] = {
            "model": settings.llm_model_name,
            "google_api_key": settings.gemini_api_key,
            "timeout": 90,
            "max_retries": 2,
        }
        kwargs.update(overrides)
        return ChatGoogleGenerativeAI(**kwargs)

    kwargs = {
        "model": settings.llm_model_name,
        "temperature": 0,
        "api_key": settings.openai_api_key,
        "timeout": 60,
        "max_retries": 2,
    }
    if settings.openai_base_url:
        kwargs["base_url"] = settings.openai_base_url
    kwargs.update(overrides)
    return ChatOpenAI(**kwargs)


def build_embeddings(settings: Settings) -> Any:
    if settings.resolved_llm_provider == "gemini":
        from langchain_google_genai import GoogleGenerativeAIEmbeddings

        return GoogleGenerativeAIEmbeddings(
            model=settings.embedding_model_name,
            google_api_key=settings.gemini_api_key,
        )

    kwargs: dict[str, Any] = {
        "model": settings.embedding_model_name,
        "api_key": settings.openai_api_key,
        # Send plain text instead of tiktoken token IDs so OpenAI-compatible
        # gateways can also serve embeddings.
        "check_embedding_ctx_length": False,
    }
    if settings.openai_base_url:
        kwargs["base_url"] = settings.openai_base_url
    return OpenAIEmbeddings(**kwargs)
