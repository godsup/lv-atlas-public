"""Public API for military planes and ships: the latest cached positions, with their licence.

Visitors only ever read the cache; the worker refreshes it (app/military/feeds.py).
"""

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, HTTPException, Response, status
from pydantic import BaseModel

from app.api.stories import SessionDep
from app.military.feeds import PROVIDERS, Kind
from app.models import MilitarySnapshot

router = APIRouter(tags=["military"])

# Past this, a position says nothing about where something is now: show none rather than old ones.
STALE_AFTER = timedelta(minutes=15)


class Contact(BaseModel):
    id: str
    name: str | None
    registration: str | None
    type: str | None
    country: str | None
    lon: float
    lat: float
    altitude_m: int | None
    on_ground: bool
    speed_kn: float | None
    heading: int | None
    seen_at: datetime


class MilitaryOut(BaseModel):
    kind: Kind
    source: str
    source_url: str
    license: str
    license_url: str
    fetched_at: datetime
    stale: bool
    contacts: list[Contact]


@router.get("/military/{kind}", response_model=MilitaryOut)
def military(kind: Kind, session: SessionDep, response: Response) -> MilitaryOut:
    snapshot = session.get(MilitarySnapshot, kind)
    if snapshot is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no positions yet")
    response.headers["Cache-Control"] = "public, max-age=30"
    provider = PROVIDERS[kind]
    stale = datetime.now(UTC) - snapshot.fetched_at > STALE_AFTER
    return MilitaryOut(
        kind=kind,
        source=provider.name,
        source_url=provider.url,
        license=provider.license,
        license_url=provider.license_url,
        fetched_at=snapshot.fetched_at,
        stale=stale,
        contacts=[] if stale else [Contact.model_validate(c) for c in snapshot.contacts],
    )
