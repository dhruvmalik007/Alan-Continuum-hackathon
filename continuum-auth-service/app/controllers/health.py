from fastapi import APIRouter

from app.dependencies import DatabaseDep, SettingsDep
from app.views.session import HealthView

router = APIRouter(prefix="/health", tags=["health"])


@router.get("", response_model=HealthView)
def health(settings: SettingsDep, database: DatabaseDep) -> HealthView:
    return HealthView(
        build=settings.build,
        db=database.ping(),
        auth_mode=settings.auth_mode,
    )
