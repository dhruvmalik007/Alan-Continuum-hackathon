from fastapi import APIRouter, Response, status

from app.dependencies import DatabaseDep, SettingsDep
from app.views.health import HealthView, LivenessView, ReadinessView

router = APIRouter(prefix="/health", tags=["health"])


# `def`, not `async def`: the database driver is blocking, so FastAPI runs these in a thread.
@router.get("", response_model=HealthView)
def health(settings: SettingsDep, database: DatabaseDep) -> HealthView:
    """Always 200. `db` tells whether the database answers."""
    return HealthView(build=settings.build, db=database.ping())


@router.get("/live", response_model=LivenessView)
def live() -> LivenessView:
    """The process is up. Does not touch the database."""
    return LivenessView()


@router.get("/ready", response_model=ReadinessView, responses={503: {"model": ReadinessView}})
def ready(database: DatabaseDep, response: Response) -> ReadinessView:
    """503 while the database does not answer."""
    db = database.ping()
    if not db:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadinessView(status="ok" if db else "unavailable", db=db)
