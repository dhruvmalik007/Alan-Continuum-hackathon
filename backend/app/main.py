"""Alan Continuum API: BE-01 skeleton. Health check reports build SHA and DB connectivity."""
import json
import logging
import os
import sys
from functools import lru_cache

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import Engine, create_engine, text


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return json.dumps({"level": record.levelname, "logger": record.name, "msg": record.getMessage()})


handler = logging.StreamHandler(sys.stdout)
handler.setFormatter(JsonFormatter())
logging.basicConfig(level=logging.INFO, handlers=[handler])
log = logging.getLogger("continuum")

BUILD = os.environ.get("BUILD", os.environ.get("COMMIT_ID", "dev"))[:7]
AI_MODEL = os.environ.get("HACKATHON_AI_MODEL", "claude-sonnet")

app = FastAPI(title="Alan Continuum API", docs_url="/docs")
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get("CORS_ORIGINS", "*").split(","),
    allow_methods=["*"],
    allow_headers=["*"],
)


def _db_url() -> str | None:
    url = os.environ.get("DATABASE_URL")
    if url and url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql+psycopg://", 1)
    elif url and url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg://", 1)
    return url


@lru_cache(maxsize=1)
def _engine(url: str) -> Engine:
    """Created on first use, then shared by every health check."""
    return create_engine(url, pool_pre_ping=True, connect_args={"connect_timeout": 3})


def db_ok() -> bool:
    url = _db_url()
    if not url:
        return False
    try:
        with _engine(url).connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception as exc:  # health must never raise
        log.warning("db check failed: %s", type(exc).__name__)
        return False


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "build": BUILD, "db": db_ok()}


class ChatRequest(BaseModel):
    message: str
    max_tokens: int = 1024


@app.get("/v1/ai/health")
def ai_health() -> dict:
    return {
        "configured": bool(os.environ.get("HACKATHON_AI_BASE_URL") and os.environ.get("HACKATHON_AI_KEY")),
        "model": AI_MODEL,
    }


@app.post("/v1/ai/chat")
def ai_chat(request: ChatRequest) -> dict:
    base_url = os.environ.get("HACKATHON_AI_BASE_URL", "")
    api_key = os.environ.get("HACKATHON_AI_KEY", "")
    if not base_url or not api_key:
        raise HTTPException(
            status_code=503,
            detail="HACKATHON_AI_BASE_URL and HACKATHON_AI_KEY must be set",
        )
    try:
        import anthropic

        client = anthropic.Anthropic(base_url=base_url, api_key=api_key)
        message = client.messages.create(
            model=AI_MODEL,
            max_tokens=request.max_tokens,
            messages=[{"role": "user", "content": request.message}],
        )
        reply = "".join(
            block.text for block in message.content if getattr(block, "type", None) == "text"
        )
    except Exception as exc:
        log.warning("claude gateway call failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=502,
            detail=f"Claude gateway call failed: {type(exc).__name__}",
        ) from exc
    return {"reply": reply, "model": AI_MODEL}
