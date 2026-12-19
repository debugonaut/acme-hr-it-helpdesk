"""FastAPI app: chat API, voice API and the web voice interface."""
from __future__ import annotations

import base64
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.agent import AgentService
from app.config import get_settings
from app.guardrails import REFUSAL_OUT_OF_SCOPE
from app.voice import VoiceError, synthesize, transcribe

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("helpdesk")

STATIC_DIR = Path(__file__).resolve().parent / "static"
MAX_AUDIO_BYTES = 20 * 1024 * 1024


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    logger.info("Starting helpdesk agent (llm=%s, ticket_provider=%s)", settings.llm_model, settings.ticket_provider)
    app.state.settings = settings
    app.state.agent = await AgentService.create(settings)
    yield


app = FastAPI(title="Acme HR/IT Helpdesk Agent", version="1.0.0", lifespan=lifespan)

_settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in _settings.cors_origins.split(",") if o.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
)


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=4000)
    employee_id: str | None = Field(default=None, max_length=20)


@app.get("/api/health")
async def health() -> dict[str, Any]:
    settings = app.state.settings
    return {
        "status": "ok",
        "llm_provider": settings.resolved_llm_provider,
        "llm_model": settings.llm_model_name,
        "stt_provider": settings.stt_provider,
        "tts_provider": settings.tts_provider,
        "ticket_provider": settings.ticket_provider,
        "policies_indexed": app.state.agent.store.count() if app.state.agent.store is not None else 0,
        "tools": sorted(t.name for t in app.state.agent.tools),
    }


@app.post("/api/chat")
async def chat(request: ChatRequest) -> dict[str, Any]:
    answer = await app.state.agent.ask(request.question, request.employee_id)
    return answer.to_dict()


_EXT_BY_MIME = {
    "audio/webm": "audio.webm",
    "video/webm": "audio.webm",
    "audio/ogg": "audio.ogg",
    "audio/mp4": "audio.mp4",
    "video/mp4": "audio.mp4",
    "audio/m4a": "audio.m4a",
    "audio/x-m4a": "audio.m4a",
    "audio/mpeg": "audio.mp3",
    "audio/wav": "audio.wav",
    "audio/x-wav": "audio.wav",
}


@app.post("/api/voice")
async def voice(
    audio: UploadFile = File(...),
    employee_id: str | None = Form(default=None),
) -> dict[str, Any]:
    """Speech in -> transcript -> same guardrails and agent -> spoken answer."""
    settings = app.state.settings
    agent: AgentService = app.state.agent

    data = await audio.read()
    if not data:
        raise HTTPException(status_code=400, detail="Empty audio recording.")
    if len(data) > MAX_AUDIO_BYTES:
        raise HTTPException(status_code=413, detail="Audio recording is too long.")
    content_type = (audio.content_type or "audio/webm").split(";")[0].strip().lower()
    filename = _EXT_BY_MIME.get(content_type, "audio.webm")

    try:
        transcript = await transcribe(data, content_type, settings, filename=filename)
    except VoiceError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    logger.info("voice transcript=%r", transcript[:300])

    if not transcript.strip():
        result: dict[str, Any] = {
            "answer": "I did not hear a question. Please try again.",
            "blocked": True,
            "category": "out_of_scope",
            "block_rule": "empty_transcript",
            "sources": [],
            "tool_calls": [],
            "redactions": [],
        }
    else:
        # Spoken words go through exactly the same agent input guard as typed text.
        result = (await agent.ask(transcript, employee_id)).to_dict()

    try:
        speech, mime = await synthesize(result["answer"], settings)
    except VoiceError as exc:
        raise HTTPException(status_code=502, detail=f"Answer was computed but TTS failed: {exc}") from exc

    result.update(
        {
            "transcript": transcript,
            "audio_base64": base64.b64encode(speech).decode("ascii"),
            "audio_mime": mime,
            "stt_provider": settings.stt_provider,
            "tts_provider": settings.tts_provider,
        }
    )
    return result


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(str(STATIC_DIR / "index.html"))


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="127.0.0.1", port=8000, reload=False)
