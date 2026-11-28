"""C: HTTP routes. They validate input, call a service and return a view."""

from fastapi import APIRouter

from app.controllers import (
    ai,
    auth,
    documents,
    handoff,
    health,
    pairing,
    profile,
    telegram,
    voice,
    voice_events,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(profile.router)
api_router.include_router(documents.router)
api_router.include_router(ai.router)
api_router.include_router(pairing.router)
api_router.include_router(telegram.router)
api_router.include_router(handoff.router)
api_router.include_router(voice_events.router)
api_router.include_router(voice.router)
