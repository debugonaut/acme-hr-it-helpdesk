import asyncio
import struct

import pytest

from app.config import Settings
from app.llm import build_chat_model, build_embeddings
from app.voice import VoiceError, _pcm_to_wav, synthesize, transcribe


def test_provider_auto_selects_gemini_when_gemini_key_is_set():
    s = Settings(_env_file=None, gemini_api_key="gem-key")
    assert s.resolved_llm_provider == "gemini"
    assert s.llm_api_key == "gem-key"


def test_gemini_default_model_names_replace_openai_defaults():
    s = Settings(_env_file=None, gemini_api_key="gem-key", llm_model="gpt-4o-mini", embedding_model="text-embedding-3-small")
    assert s.resolved_llm_provider == "gemini"
    assert s.llm_model_name == "gemini-3.5-flash-lite"
    assert s.embedding_model_name == "gemini-embedding-001"
    custom = Settings(_env_file=None, gemini_api_key="gem-key", llm_model="gemini-3.8-flash", embedding_model="gemini-embedding-001")
    assert custom.llm_model_name == "gemini-3.8-flash"
    assert custom.embedding_model_name == "gemini-embedding-001"


def test_provider_auto_selects_openai_when_only_openai_key_is_set():
    s = Settings(_env_file=None, openai_api_key="oa-key")
    assert s.resolved_llm_provider == "openai"
    assert s.llm_api_key == "oa-key"


def test_explicit_provider_overrides_auto():
    s = Settings(_env_file=None, llm_provider="openai", openai_api_key="oa-key", gemini_api_key="gem-key")
    assert s.resolved_llm_provider == "openai"
    assert s.llm_api_key == "oa-key"


def test_gemini_factories_build_langchain_clients():
    pytest.importorskip("langchain_google_genai")
    s = Settings(
        _env_file=None,
        llm_provider="gemini",
        gemini_api_key="gem-key",
        llm_model="gemini-3.5-flash-lite",
        embedding_model="gemini-embedding-001",
    )
    llm = build_chat_model(s)
    emb = build_embeddings(s)
    assert type(llm).__name__ == "ChatGoogleGenerativeAI"
    assert type(emb).__name__ == "GoogleGenerativeAIEmbeddings"


def test_openai_factories_use_base_url_and_raw_text_embeddings():
    s = Settings(
        _env_file=None,
        llm_provider="openai",
        openai_api_key="oa-key",
        openai_base_url="https://example.invalid/v1",
    )
    llm = build_chat_model(s)
    emb = build_embeddings(s)
    assert type(llm).__name__ == "ChatOpenAI"
    assert emb.check_embedding_ctx_length is False
    assert llm.openai_api_base == "https://example.invalid/v1"


def test_pcm_to_wav_adds_a_valid_header():
    pcm = b"\x01\x02\x03\x04" * 10
    wav = _pcm_to_wav(pcm, sample_rate=24000)
    assert wav[:4] == b"RIFF"
    assert wav[8:12] == b"WAVE"
    assert wav[36:40] == b"data"
    assert struct.unpack("<I", wav[40:44])[0] == len(pcm)
    assert struct.unpack("<I", wav[24:28])[0] == 24000
    assert wav[44:] == pcm


def test_gemini_voice_requires_a_key():
    s = Settings(_env_file=None, llm_provider="gemini", openai_api_key="")
    with pytest.raises(VoiceError):
        asyncio.run(transcribe(b"audio", "audio/webm", s))
    with pytest.raises(VoiceError):
        asyncio.run(synthesize("hello", s))
