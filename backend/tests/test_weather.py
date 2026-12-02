"""Weather layers: fetching from a fake Open-Meteo, caching, and the public endpoint."""

from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import httpx2 as httpx
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app.models import WeatherSnapshot
from app.weather.openmeteo import GRID, KEEP, refresh

NOW = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)
STORM_AT = (21.0, 57.0)  # off Kurzeme, a grid point


class FakeOpenMeteo:
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.fail = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.fail:
            return httpx.Response(503)
        query = parse_qs(urlsplit(str(request.url)).query)
        lats = [float(x) for x in query["latitude"][0].split(",")]
        lons = [float(x) for x in query["longitude"][0].split(",")]
        marine = "marine" in str(request.url)
        results = []
        for lat, lon in zip(lats, lons, strict=True):
            stormy = (lon, lat) == STORM_AT
            land = lon > 24  # crude: the east is land, so no waves there
            current = (
                {
                    "time": "2026-12-02T12:00",
                    "wave_height": None if land else (5.2 if stormy else 1.1),
                    "wave_direction": None if land else 230,
                    "wave_period": None if land else 6,
                }
                if marine
                else {
                    "time": "2026-12-02T12:00",
                    "wind_speed_10m": 19.0 if stormy else 6.5,
                    "wind_direction_10m": 225,
                    "wind_gusts_10m": 27.0 if stormy else 9.0,
                }
            )
            results.append({"latitude": lat, "longitude": lon, "current": current})
        return httpx.Response(200, json=results)


def fetch(db: Engine, web: FakeOpenMeteo, now: datetime = NOW, key: str | None = None) -> bool:
    with httpx.Client(transport=httpx.MockTransport(web)) as client:
        return refresh(db, client, now, key)


def test_a_refresh_stores_the_whole_grid(db: Engine) -> None:
    web = FakeOpenMeteo()
    assert fetch(db, web)
    # 224 points in chunks of 100: three requests per API.
    assert len(web.requests) == 6
    assert {r.url.host for r in web.requests} == {"api.open-meteo.com", "marine-api.open-meteo.com"}
    assert all("apikey" not in str(r.url) for r in web.requests)
    with Session(db) as session:
        snapshot = session.scalars(select(WeatherSnapshot)).one()
        assert len(snapshot.data["wind"]["speed"]) == GRID.nx * GRID.ny
        assert snapshot.valid_at == NOW


def test_a_paid_key_uses_the_customer_endpoints(db: Engine) -> None:
    web = FakeOpenMeteo()
    fetch(db, web, key="test-key")
    assert all(r.url.host.startswith("customer-") for r in web.requests)
    assert all("apikey=test-key" in str(r.url) for r in web.requests)


def test_a_failed_refresh_keeps_the_last_snapshot(db: Engine) -> None:
    web = FakeOpenMeteo()
    fetch(db, web)
    web.fail = True
    assert not fetch(db, web, NOW + timedelta(hours=3))
    with Session(db) as session:
        assert session.scalar(select(func.count()).select_from(WeatherSnapshot)) == 1


def test_only_recent_snapshots_are_kept(db: Engine) -> None:
    web = FakeOpenMeteo()
    for hour in range(KEEP + 3):
        fetch(db, web, NOW + timedelta(hours=3 * hour))
    with Session(db) as session:
        assert session.scalar(select(func.count()).select_from(WeatherSnapshot)) == KEEP


def test_the_endpoint_serves_the_cache_with_storms(client: TestClient, db: Engine) -> None:
    assert client.get("/api/weather").status_code == 404  # nothing fetched yet
    fetch(db, FakeOpenMeteo(), datetime.now(UTC))
    response = client.get("/api/weather")
    assert response.status_code == 200
    assert "max-age" in response.headers["cache-control"]
    body = response.json()
    assert body["attribution"].startswith("Weather data by Open-Meteo.com")
    assert body["stale"] is False
    assert body["storms"] == [
        {"lon": STORM_AT[0], "lat": STORM_AT[1], "reasons": ["wind", "gusts", "waves"]}
    ]
    assert body["waves"]["height"][-1] is None  # north-east corner is "land"


def test_an_old_snapshot_is_marked_stale(client: TestClient, db: Engine) -> None:
    fetch(db, FakeOpenMeteo(), datetime.now(UTC) - timedelta(hours=13))
    assert client.get("/api/weather").json()["stale"] is True
