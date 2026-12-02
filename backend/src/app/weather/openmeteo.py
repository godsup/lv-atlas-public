"""Wind and waves from Open-Meteo, on a coarse grid over the Baltic and the Nordics.

- **Fetched by the worker** every few hours (WEATHER_REFRESH_HOURS) and stored as a snapshot.
  Visitors read the snapshot, never the provider.
- **Budget:** 16 by 14 = 224 points, two APIs, so 448 location calls per refresh. Every 3 hours
  that is about 3,600 a day, well under the free tier's 10,000 even if every location counts.
- **Terms:** the free API is for non-commercial use only (see docs/decisions.md). With a paid
  plan, OPEN_METEO_API_KEY switches the requests to the customer endpoint.
- **Attribution** (CC BY 4.0): "Weather data by Open-Meteo.com", shown next to the layers.
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx2 as httpx
from sqlalchemy import Engine, delete, select
from sqlalchemy.orm import Session

from app.models import WeatherSnapshot

log = logging.getLogger(__name__)

SOURCE = "Open-Meteo"
CHUNK = 100  # locations per request, to keep URLs short
KEEP = 8  # snapshots kept


@dataclass(frozen=True)
class Grid:
    lon0: float = 9.0
    lat0: float = 53.0
    dlon: float = 1.5
    dlat: float = 1.0
    nx: int = 16
    ny: int = 14

    def points(self) -> list[tuple[float, float]]:
        """(longitude, latitude) row by row from the south-west corner: index = j * nx + i."""
        return [
            (round(self.lon0 + i * self.dlon, 4), round(self.lat0 + j * self.dlat, 4))
            for j in range(self.ny)
            for i in range(self.nx)
        ]

    def as_dict(self) -> dict[str, float | int]:
        return {
            "lon0": self.lon0,
            "lat0": self.lat0,
            "dlon": self.dlon,
            "dlat": self.dlat,
            "nx": self.nx,
            "ny": self.ny,
        }


GRID = Grid()


def _endpoints(api_key: str | None) -> tuple[str, str, dict[str, str]]:
    if api_key:
        return (
            "https://customer-api.open-meteo.com/v1/forecast",
            "https://customer-marine-api.open-meteo.com/v1/marine",
            {"apikey": api_key},
        )
    return (
        "https://api.open-meteo.com/v1/forecast",
        "https://marine-api.open-meteo.com/v1/marine",
        {},
    )


def _number(value: Any) -> float | None:
    if isinstance(value, int | float) and not isinstance(value, bool):
        return round(float(value), 2)
    return None


def _current(
    client: httpx.Client,
    url: str,
    points: Sequence[tuple[float, float]],
    variables: Sequence[str],
    extra: dict[str, str],
) -> tuple[list[dict[str, Any]], str | None]:
    """The provider's "current" values for each point, in order, and their time."""
    rows: list[dict[str, Any]] = []
    valid: str | None = None
    for start in range(0, len(points), CHUNK):
        chunk = points[start : start + CHUNK]
        params = {
            "latitude": ",".join(str(lat) for _, lat in chunk),
            "longitude": ",".join(str(lon) for lon, _ in chunk),
            "current": ",".join(variables),
            "wind_speed_unit": "ms",
            "timezone": "GMT",
            **extra,
        }
        response = client.get(url, params=params)
        response.raise_for_status()
        body = response.json()
        results = body if isinstance(body, list) else [body]
        if len(results) != len(chunk):
            raise ValueError(f"{url}: asked for {len(chunk)} points, got {len(results)}")
        for result in results:
            current = result.get("current") if isinstance(result, dict) else None
            current = current if isinstance(current, dict) else {}
            valid = valid or current.get("time")
            rows.append(current)
    return rows, valid


def fetch_snapshot(client: httpx.Client, api_key: str | None = None) -> dict[str, Any]:
    forecast, marine, extra = _endpoints(api_key)
    points = GRID.points()
    wind, valid = _current(
        client,
        forecast,
        points,
        ("wind_speed_10m", "wind_direction_10m", "wind_gusts_10m"),
        extra,
    )
    waves, _ = _current(
        client, marine, points, ("wave_height", "wave_direction", "wave_period"), extra
    )
    return {
        "grid": GRID.as_dict(),
        "valid_at": (valid or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M")) + "Z",
        "wind": {
            "speed": [_number(row.get("wind_speed_10m")) for row in wind],
            "direction": [_number(row.get("wind_direction_10m")) for row in wind],
            "gusts": [_number(row.get("wind_gusts_10m")) for row in wind],
        },
        # Land points have no waves: null.
        "waves": {
            "height": [_number(row.get("wave_height")) for row in waves],
            "direction": [_number(row.get("wave_direction")) for row in waves],
            "period": [_number(row.get("wave_period")) for row in waves],
        },
    }


def refresh(engine: Engine, client: httpx.Client, now: datetime, api_key: str | None) -> bool:
    """Fetch a new snapshot and store it. On failure the last good snapshot stays in use."""
    try:
        data = fetch_snapshot(client, api_key)
    except (httpx.HTTPError, ValueError) as error:
        log.warning("weather refresh failed, keeping the last snapshot: %s", error)
        return False
    valid_at = datetime.fromisoformat(str(data["valid_at"]).replace("Z", "+00:00"))
    with Session(engine) as session, session.begin():
        session.add(WeatherSnapshot(fetched_at=now, valid_at=valid_at, source=SOURCE, data=data))
        session.flush()
        keep = select(WeatherSnapshot.id).order_by(WeatherSnapshot.fetched_at.desc()).limit(KEEP)
        session.execute(delete(WeatherSnapshot).where(WeatherSnapshot.id.not_in(keep)))
    return True


def latest(session: Session) -> WeatherSnapshot | None:
    return session.scalar(select(WeatherSnapshot).order_by(WeatherSnapshot.fetched_at.desc()))
