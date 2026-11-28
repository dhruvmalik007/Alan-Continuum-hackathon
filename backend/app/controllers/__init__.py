"""C: HTTP routes. They validate input, call a service and return a view."""

from fastapi import APIRouter

from app.controllers import ai, health

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(ai.router)
