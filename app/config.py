"""Application settings, loaded from environment variables (and .env)."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=str(PROJECT_ROOT / ".env"), extra="ignore")

    # --- LLM and embeddings ---
    # llm_provider: "auto" (Gemini if GEMINI_API_KEY is set, else OpenAI), "openai" or "gemini"
    llm_provider: str = "auto"
    openai_api_key: str = ""
    openai_base_url: str = ""  # optional: any OpenAI-compatible endpoint
    gemini_api_key: str = ""
    llm_model: str = "gpt-4o-mini"
    embedding_model: str = "text-embedding-3-small"

    # --- RAG (Chroma vector database) ---
    chroma_dir: str = str(PROJECT_ROOT / ".chroma")
    policies_dir: str = str(PROJECT_ROOT / "policies")
    rag_top_k: int = 4
    rag_min_similarity: float = 0.25

    # --- MCP Postgres server ---
    database_url: str = "postgresql://helpdesk:helpdesk@localhost:5432/helpdesk"
    mcp_database_url: str = ""  # read-only role used by the MCP server; defaults to database_url
    mcp_transport: str = "stdio"  # stdio runs `python -m mcp_server.postgres_server` as a subprocess

    # --- Guardrails ---
    allowed_email_domains: str = "acme.com"

    # --- Tickets ---
    ticket_provider: str = "mock"  # "mock" (Postgres) or "monday"
    monday_api_key: str = ""
    monday_board_id: str = ""
    monday_category_column_id: str = ""
    monday_description_column_id: str = ""
    monday_priority_column_id: str = ""

    # --- Voice ---
    stt_provider: str = "openai"  # "openai" (Whisper), "gemini" or "deepgram"
    stt_model: str = "whisper-1"
    deepgram_api_key: str = ""
    deepgram_model: str = "nova-3"
    tts_provider: str = "openai"  # "openai", "gemini" or "elevenlabs"
    tts_model: str = "tts-1"
    tts_voice: str = "alloy"
    elevenlabs_api_key: str = ""
    elevenlabs_voice_id: str = "21m00Tcm4TlvDq8ikWAM"
    elevenlabs_model: str = "eleven_multilingual_v2"

    # --- Agent ---
    max_tool_iterations: int = 6
    cors_origins: str = "http://localhost:8000,http://127.0.0.1:8000"

    @property
    def allowed_domains(self) -> set[str]:
        return {d.strip().lower() for d in self.allowed_email_domains.split(",") if d.strip()}

    @property
    def mcp_db_url(self) -> str:
        return self.mcp_database_url or self.database_url

    @property
    def resolved_llm_provider(self) -> str:
        provider = self.llm_provider.strip().lower()
        if provider in ("openai", "gemini"):
            return provider
        return "gemini" if self.gemini_api_key else "openai"

    @property
    def llm_api_key(self) -> str:
        return self.gemini_api_key if self.resolved_llm_provider == "gemini" else self.openai_api_key

    @property
    def llm_model_name(self) -> str:
        """Model name for the active provider. OpenAI default names map to Gemini defaults."""
        model = self.llm_model.strip()
        if self.resolved_llm_provider == "gemini" and model in ("gpt-4o-mini", "gpt-4o"):
            return "gemini-3.5-flash-lite"
        return model

    @property
    def embedding_model_name(self) -> str:
        model = self.embedding_model.strip()
        if self.resolved_llm_provider == "gemini" and model in ("text-embedding-3-small", "text-embedding-3-large"):
            return "gemini-embedding-001"
        return model


@lru_cache
def get_settings() -> Settings:
    return Settings()
