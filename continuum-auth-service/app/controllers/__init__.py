from fastapi import APIRouter

from app.controllers import health, session, state

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(session.router)
api_router.include_router(state.router)
