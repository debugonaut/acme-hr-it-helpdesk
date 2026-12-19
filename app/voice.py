"""Speech-to-text and text-to-speech providers (OpenAI/Whisper, Deepgram, Gemini, ElevenLabs)."""
from __future__ import annotations

import base64
import logging
import re
import struct

import httpx

from app.config import Settings

logger = logging.getLogger(__name__)

GEMINI_NATIVE_URL = "https://generativelanguage.googleapis.com/v1beta"
GEMINI_STT_PROMPT = (
    "Transcribe this audio exactly as spoken. Return only the transcript as plain text, "
    "with no extra words and no markdown."
)


class VoiceError(RuntimeError):
    """Raised when the speech provider fails."""


def _openai_base(settings: Settings) -> str:
    return (settings.openai_base_url or "https://api.openai.com/v1").rstrip("/")


async def transcribe(audio: bytes, content_type: str, settings: Settings, filename: str = "audio.webm") -> str:
    """Convert spoken audio to text. The text then goes through the same guardrails as typed input."""
    if not audio:
        raise VoiceError("The audio recording is empty.")
    provider = settings.stt_provider.lower()
    try:
        if provider == "deepgram":
            return await _transcribe_deepgram(audio, content_type, settings)
        if provider == "gemini":
            return await _transcribe_gemini(audio, content_type, settings)
        return await _transcribe_openai(audio, content_type, settings, filename)
    except httpx.HTTPError as exc:
        logger.exception("STT request failed")
        raise VoiceError(f"Speech-to-text request failed: {exc.__class__.__name__}") from exc


async def _transcribe_openai(audio: bytes, content_type: str, settings: Settings, filename: str) -> str:
    if not settings.openai_api_key:
        raise VoiceError("OPENAI_API_KEY is not set.")
    async with httpx.AsyncClient(timeout=90) as client:
        response = await client.post(
            f"{_openai_base(settings)}/audio/transcriptions",
            headers={"Authorization": f"Bearer {settings.openai_api_key}"},
            files={"file": (filename, audio, content_type or "application/octet-stream")},
            data={"model": settings.stt_model, "response_format": "json"},
        )
    if response.status_code >= 400:
        raise VoiceError(f"Speech-to-text failed ({response.status_code}): {response.text[:200]}")
    return str(response.json().get("text", "")).strip()


async def _transcribe_gemini(audio: bytes, content_type: str, settings: Settings) -> str:
    """Transcribe with a Gemini multimodal model (native generateContent call)."""
    if not settings.gemini_api_key:
        raise VoiceError("GEMINI_API_KEY is not set.")
    mime = content_type if content_type and content_type.startswith("audio/") else "audio/webm"
    if content_type == "video/mp4":
        mime = "audio/mp4"
    elif content_type == "video/webm":
        mime = "audio/webm"
    body = {
        "contents": [
            {
                "parts": [
                    {"inline_data": {"mime_type": mime, "data": base64.b64encode(audio).decode("ascii")}},
                    {"text": GEMINI_STT_PROMPT},
                ]
            }
        ]
    }
    async with httpx.AsyncClient(timeout=120) as client:
        response = await client.post(
            f"{GEMINI_NATIVE_URL}/models/{settings.stt_model}:generateContent",
            headers={"x-goog-api-key": settings.gemini_api_key, "Content-Type": "application/json"},
            json=body,
        )
    if response.status_code >= 400:
        raise VoiceError(f"Speech-to-text failed ({response.status_code}): {response.text[:200]}")
    try:
        parts = response.json()["candidates"][0]["content"]["parts"]
    except (KeyError, IndexError, ValueError) as exc:
        raise VoiceError("Unexpected Gemini speech-to-text response.") from exc
    transcript = "".join(str(p.get("text", "")) for p in parts if not p.get("thought")).strip()
    # Some models add light markdown (for example ">**text**"). Keep plain text for the guardrails.
    transcript = re.sub(r"\*\*|__|`", "", transcript)
    transcript = re.sub(r"^\s*>+\s*", "", transcript, flags=re.MULTILINE)
    return re.sub(r"\s+", " ", transcript).strip()


async def _transcribe_deepgram(audio: bytes, content_type: str, settings: Settings) -> str:
    if not settings.deepgram_api_key:
        raise VoiceError("DEEPGRAM_API_KEY is not set.")
    async with httpx.AsyncClient(timeout=90) as client:
        response = await client.post(
            "https://api.deepgram.com/v1/listen",
            params={"model": settings.deepgram_model, "smart_format": "true", "punctuate": "true"},
            headers={
                "Authorization": f"Token {settings.deepgram_api_key}",
                "Content-Type": content_type or "audio/webm",
            },
            content=audio,
        )
    if response.status_code >= 400:
        raise VoiceError(f"Speech-to-text failed ({response.status_code}): {response.text[:200]}")
    try:
        alternatives = response.json()["results"]["channels"][0]["alternatives"]
        return str(alternatives[0].get("transcript", "")).strip()
    except (KeyError, IndexError, ValueError) as exc:
        raise VoiceError("Unexpected Deepgram response.") from exc


async def synthesize(text: str, settings: Settings) -> tuple[bytes, str]:
    """Convert the (already redacted) answer text to speech. Returns (audio bytes, mime type)."""
    text = (text or "").strip()
    if not text:
        raise VoiceError("There is no text to speak.")
    # Remove light markdown markers so the voice does not read symbols aloud.
    text = re.sub(r"\*\*|__|`|^#+\s*", "", text, flags=re.MULTILINE)
    text = re.sub(r"\s+", " ", text).strip()
    text = text[:2500]
    provider = settings.tts_provider.lower()
    try:
        if provider == "elevenlabs":
            return await _synthesize_elevenlabs(text, settings)
        if provider == "gemini":
            return await _synthesize_gemini(text, settings)
        return await _synthesize_openai(text, settings)
    except httpx.HTTPError as exc:
        logger.exception("TTS request failed")
        raise VoiceError(f"Text-to-speech request failed: {exc.__class__.__name__}") from exc


def _pcm_to_wav(pcm: bytes, sample_rate: int = 24000, channels: int = 1, width: int = 2) -> bytes:
    """Wrap raw 16-bit PCM from Gemini TTS in a WAV header so browsers can play it."""
    header = (
        b"RIFF"
        + struct.pack("<I", 36 + len(pcm))
        + b"WAVEfmt "
        + struct.pack("<IHHIIHH", 16, 1, channels, sample_rate, sample_rate * channels * width, channels * width, width * 8)
        + b"data"
        + struct.pack("<I", len(pcm))
    )
    return header + pcm


async def _synthesize_gemini(text: str, settings: Settings) -> tuple[bytes, str]:
    """Speak with a Gemini TTS model (native generateContent call). Returns WAV audio."""
    if not settings.gemini_api_key:
        raise VoiceError("GEMINI_API_KEY is not set.")
    body = {
        "contents": [{"parts": [{"text": text}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": settings.tts_voice}}},
        },
    }
    async with httpx.AsyncClient(timeout=120) as client:
        response = await client.post(
            f"{GEMINI_NATIVE_URL}/models/{settings.tts_model}:generateContent",
            headers={"x-goog-api-key": settings.gemini_api_key, "Content-Type": "application/json"},
            json=body,
        )
    if response.status_code >= 400:
        raise VoiceError(f"Text-to-speech failed ({response.status_code}): {response.text[:200]}")
    try:
        parts = response.json()["candidates"][0]["content"]["parts"]
    except (KeyError, IndexError, ValueError) as exc:
        raise VoiceError("Unexpected Gemini text-to-speech response.") from exc
    for part in parts:
        inline = part.get("inlineData") or part.get("inline_data")
        if not inline:
            continue
        mime = str(inline.get("mimeType") or inline.get("mime_type") or "audio/wav")
        data = base64.b64decode(inline.get("data", ""))
        if not data:
            continue
        if mime.startswith("audio/wav") or mime.startswith("audio/x-wav"):
            return data, "audio/wav"
        if "pcm" in mime.lower() or mime.startswith("audio/L16"):
            rate = 24000
            if "rate=" in mime:
                try:
                    rate = int(mime.split("rate=")[-1].split(";")[0])
                except ValueError:
                    rate = 24000
            return _pcm_to_wav(data, rate), "audio/wav"
        return data, mime
    raise VoiceError("Gemini text-to-speech returned no audio.")


async def _synthesize_openai(text: str, settings: Settings) -> tuple[bytes, str]:
    if not settings.openai_api_key:
        raise VoiceError("OPENAI_API_KEY is not set.")
    async with httpx.AsyncClient(timeout=90) as client:
        response = await client.post(
            f"{_openai_base(settings)}/audio/speech",
            headers={"Authorization": f"Bearer {settings.openai_api_key}"},
            json={"model": settings.tts_model, "voice": settings.tts_voice, "input": text, "response_format": "mp3"},
        )
    if response.status_code >= 400:
        raise VoiceError(f"Text-to-speech failed ({response.status_code}): {response.text[:200]}")
    return response.content, "audio/mpeg"


async def _synthesize_elevenlabs(text: str, settings: Settings) -> tuple[bytes, str]:
    if not settings.elevenlabs_api_key:
        raise VoiceError("ELEVENLABS_API_KEY is not set.")
    async with httpx.AsyncClient(timeout=90) as client:
        response = await client.post(
            f"https://api.elevenlabs.io/v1/text-to-speech/{settings.elevenlabs_voice_id}",
            params={"output_format": "mp3_44100_128"},
            headers={"xi-api-key": settings.elevenlabs_api_key, "Content-Type": "application/json"},
            json={"text": text, "model_id": settings.elevenlabs_model},
        )
    if response.status_code >= 400:
        raise VoiceError(f"Text-to-speech failed ({response.status_code}): {response.text[:200]}")
    return response.content, "audio/mpeg"
