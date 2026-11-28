"""HTTP boundary for the Kyutai STT/TTS worker.

The model objects are intentionally injectable: tests use a fake engine and
never import torch/moshi. In the container the lifespan loads both models and
/health stays 503 until they are warm, so Qovery does not route calls early.
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from app.engine import VoiceEngine

MAX_AUDIO_BYTES = 10 * 1024 * 1024


class SynthesizeRequest(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    voice: str | None = Field(default=None, max_length=200)


def create_app(engine: VoiceEngine | None = None, load_models: bool = True) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.engine = engine or VoiceEngine(
            role=os.getenv("VOICE_ROLE", "both"),
            device=os.getenv("VOICE_DEVICE", "cuda"),
        )
        app.state.load_error = None
        if engine is None and load_models:
            try:
                app.state.engine.load()
            except Exception as exc:  # /health exposes the class/message for logs
                app.state.load_error = f"{type(exc).__name__}: {exc}"
        yield

    app = FastAPI(title="continuum-moshi-gpu", version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )

    def current_engine() -> VoiceEngine:
        current = getattr(app.state, "engine", None)
        if current is None:
            raise HTTPException(status_code=503, detail="Models are not loaded")
        return current

    @app.get("/")
    def root() -> dict:
        return {
            "service": "continuum-moshi-gpu",
            "stt": "/transcribe",
            "tts": "/synthesize",
            "health": "/health",
        }

    @app.get("/health")
    def health() -> JSONResponse:
        current = getattr(app.state, "engine", None)
        if current is None:
            return JSONResponse(
                status_code=503,
                content={"status": "loading", "warm": False, "error": None},
            )
        body = current.health()
        if app.state.load_error:
            body["error"] = app.state.load_error
        return JSONResponse(status_code=200 if body.get("warm") else 503, content=body)

    @app.post("/transcribe")
    async def transcribe(
        audio: UploadFile = File(...),
        language: str = Form("fr"),
        bias_terms: str = Form(""),
    ) -> dict:
        current = current_engine()
        if current.stt is None or not current.stt.warm:
            raise HTTPException(status_code=503, detail="STT model is not warm")
        payload = await audio.read()
        if not payload:
            raise HTTPException(status_code=422, detail="Empty audio")
        if len(payload) > MAX_AUDIO_BYTES:
            raise HTTPException(status_code=413, detail="Audio exceeds 10 MB")
        try:
            return current.stt.transcribe(payload, language=language, bias_terms=bias_terms)
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail=f"{type(exc).__name__}: {exc}"
            ) from exc

    @app.post("/synthesize")
    def synthesize(body: SynthesizeRequest) -> Response:
        current = current_engine()
        if current.tts is None or not current.tts.warm:
            raise HTTPException(status_code=503, detail="TTS model is not warm")
        try:
            wav = current.tts.synthesize(body.text, body.voice)
        except Exception as exc:
            raise HTTPException(
                status_code=500, detail=f"{type(exc).__name__}: {exc}"
            ) from exc
        return Response(content=wav, media_type="audio/wav")

    return app


app = create_app()
