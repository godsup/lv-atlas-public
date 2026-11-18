"""Health endpoint used by Docker healthchecks, the CI smoke test and the M0 status page."""

import logging
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Request, Response, status
from pydantic import BaseModel
from sqlalchemy import Engine, func, select, text
from sqlalchemy.exc import SQLAlchemyError

from app import __version__
from app.config import Settings
from app.models import WorkerHeartbeat

log = logging.getLogger(__name__)

router = APIRouter(tags=["health"])


class WorkerStatus(BaseModel):
    alive: bool
    last_seen: datetime | None
    seconds_ago: float | None


class Health(BaseModel):
    status: Literal["ok", "unavailable"]
    version: str
    database: Literal["ok", "unavailable"]
    postgis_version: str | None
    worker: WorkerStatus


@router.get("/health", response_model=Health)
def health(request: Request, response: Response) -> Health:
    engine: Engine = request.app.state.engine
    settings: Settings = request.app.state.settings
    try:
        with engine.connect() as conn:
            postgis_version = conn.execute(text("SELECT postgis_lib_version()")).scalar_one()
            # Both timestamps come from the database, so app/DB clock skew can't matter.
            last_seen, db_now = conn.execute(
                select(func.max(WorkerHeartbeat.seen_at), func.now())
            ).one()
    except SQLAlchemyError:
        log.warning("health check: database unavailable", exc_info=True)
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return Health(
            status="unavailable",
            version=__version__,
            database="unavailable",
            postgis_version=None,
            worker=WorkerStatus(alive=False, last_seen=None, seconds_ago=None),
        )

    seconds_ago = (db_now - last_seen).total_seconds() if last_seen is not None else None
    alive = seconds_ago is not None and seconds_ago <= 3 * settings.worker_heartbeat_seconds
    return Health(
        status="ok",
        version=__version__,
        database="ok",
        postgis_version=postgis_version,
        worker=WorkerStatus(
            alive=alive,
            last_seen=last_seen,
            seconds_ago=round(seconds_ago, 1) if seconds_ago is not None else None,
        ),
    )
