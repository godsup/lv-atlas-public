"""Public weather API: the latest cached snapshot of wind and waves, plus storm cells.

Visitors only ever read the cache; the worker refreshes it (app/weather/openmeteo.py).
"""

from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Response, status
from pydantic import BaseModel

from app.api.stories import SessionDep
from app.weather.openmeteo import latest

router = APIRouter(tags=["weather"])

# Gale force (Beaufort 8) wind, or rough-sea waves: the storm overlay's thresholds.
STORM_WIND_MS = 17.2
STORM_GUST_MS = 24.5
STORM_WAVE_M = 4.0
STALE_AFTER = timedelta(hours=12)


class StormCell(BaseModel):
    lon: float
    lat: float
    reasons: list[Literal["wind", "gusts", "waves"]]


class WeatherOut(BaseModel):
    source: str
    attribution: str
    attribution_url: str
    fetched_at: datetime
    valid_at: datetime
    stale: bool
    grid: dict[str, float]
    wind: dict[str, list[float | None]]
    waves: dict[str, list[float | None]]
    storms: list[StormCell]


def storm_cells(data: dict[str, Any]) -> list[StormCell]:
    grid = data["grid"]
    speeds = data["wind"]["speed"]
    gusts = data["wind"]["gusts"]
    heights = data["waves"]["height"]
    cells = []
    for index, (speed, gust, height) in enumerate(zip(speeds, gusts, heights, strict=True)):
        reasons: list[Literal["wind", "gusts", "waves"]] = []
        if speed is not None and speed >= STORM_WIND_MS:
            reasons.append("wind")
        if gust is not None and gust >= STORM_GUST_MS:
            reasons.append("gusts")
        if height is not None and height >= STORM_WAVE_M:
            reasons.append("waves")
        if reasons:
            j, i = divmod(index, int(grid["nx"]))
            cells.append(
                StormCell(
                    lon=grid["lon0"] + i * grid["dlon"],
                    lat=grid["lat0"] + j * grid["dlat"],
                    reasons=reasons,
                )
            )
    return cells


@router.get("/weather", response_model=WeatherOut)
def weather(session: SessionDep, response: Response) -> WeatherOut:
    snapshot = latest(session)
    if snapshot is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no weather data yet")
    response.headers["Cache-Control"] = "public, max-age=600"
    data = snapshot.data
    return WeatherOut(
        source=snapshot.source,
        attribution="Weather data by Open-Meteo.com (CC BY 4.0)",
        attribution_url="https://open-meteo.com/",
        fetched_at=snapshot.fetched_at,
        valid_at=snapshot.valid_at,
        stale=datetime.now(UTC) - snapshot.fetched_at > STALE_AFTER,
        grid=data["grid"],
        wind=data["wind"],
        waves=data["waves"],
        storms=storm_cells(data),
    )
