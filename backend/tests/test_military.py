"""Military planes and ships: reading fake feeds, keeping only the latest, and the endpoint."""

import json
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx2 as httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.military.countries import country_of_aircraft, country_of_ship
from app.military.feeds import KEYLESS_AIRCRAFT_SECONDS, Kind, refresh
from app.models import MilitarySnapshot
from app.worker import build_scheduler

NOW = datetime(2026, 12, 31, 12, 0, tzinfo=UTC)


def plane(**changes: Any) -> dict[str, Any]:
    return {
        "hex": "ae0679",
        "flight": "RCH1809 ",
        "r": "00-0174",
        "t": "C17",
        "dbFlags": 1,
        "alt_baro": 10_000,
        "gs": 389.8,
        "track": 76.5,
        "lat": 56.966487,
        "lon": 24.100926,
        "seen_pos": 30,
        **changes,
    }


def ship(mmsi: int, ship_type: int = 35, name: str = "M01 PARAUGS") -> dict[str, Any]:
    return {"mmsi": mmsi, "name": name, "callSign": "YLXX", "shipType": ship_type}


def report(mmsi: int, at: datetime = NOW, **changes: Any) -> dict[str, Any]:
    values = {"sog": 12.0, "cog": 184.2, "heading": 180, **changes}
    return {
        "mmsi": mmsi,
        "geometry": {"type": "Point", "coordinates": [24.0, 59.5]},
        "properties": {**values, "timestampExternal": int(at.timestamp() * 1000)},
    }


class FakeFeeds:
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.fail = False
        self.planes: Any = [plane()]
        self.ships: Any = [ship(275000001), ship(230000001, ship_type=70)]
        self.reports: Any = [report(275000001), report(230000001)]

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.fail:
            return httpx.Response(429)
        body = {
            "/v2/mil": {"ac": self.planes},
            "/api/ais/v1/vessels": self.ships,
            "/api/ais/v1/locations": {"features": self.reports},
        }[request.url.path]
        return httpx.Response(200, content=json.dumps(body))


def fetch(
    db: Engine, web: FakeFeeds, kind: Kind, now: datetime = NOW, key: str | None = None
) -> int | None:
    transport = httpx.MockTransport(web)
    with httpx.Client(transport=transport, headers={"User-Agent": "lv-atlas/test"}) as client:
        return refresh(db, client, kind, now, key)


def stored(db: Engine, kind: Kind) -> list[dict[str, Any]]:
    with Session(db) as session:
        return session.get_one(MilitarySnapshot, kind).contacts


def test_a_plane_is_stored_with_its_country_and_metric_altitude(db: Engine) -> None:
    web = FakeFeeds()
    assert fetch(db, web, "aircraft") == 1
    assert stored(db, "aircraft") == [
        {
            "id": "ae0679",
            "name": "RCH1809",
            "registration": "00-0174",
            "type": "C17",
            "country": "US",
            "lon": 24.1009,
            "lat": 56.9665,
            "altitude_m": 3048,
            "on_ground": False,
            "speed_kn": 389.8,
            "heading": 76,
            "seen_at": "2026-12-31T11:59:30+00:00",
        }
    ]
    assert "x-api-key" not in web.requests[0].headers


def test_the_adsb_key_travels_in_a_header(db: Engine) -> None:
    web = FakeFeeds()
    fetch(db, web, "aircraft", key="test-key")
    assert web.requests[0].headers["x-api-key"] == "test-key"
    assert "test-key" not in str(web.requests[0].url)


@pytest.mark.parametrize(
    "changes",
    [
        {"dbFlags": 0},  # not tagged military
        {"lat": None, "rr_lat": 57.0, "rr_lon": 24.0},  # only a rough guess of the position
        {"lat": 0, "lon": 0},
        {"lat": 1234.5},
        {"seen_pos": 600},  # heard ten minutes ago
        {"hex": "<script>"},
    ],
)
def test_unusable_planes_are_left_out(db: Engine, changes: dict[str, Any]) -> None:
    web = FakeFeeds()
    web.planes = [plane(**changes)]
    assert fetch(db, web, "aircraft") == 0


def test_broadcast_text_and_numbers_are_cleaned(db: Engine) -> None:
    web = FakeFeeds()
    web.planes = [
        plane(flight="<b>x\u202e\x00", alt_baro="ground", gs="fast", track=None, r="", t=7)
    ]
    fetch(db, web, "aircraft")
    [contact] = stored(db, "aircraft")
    assert contact["name"] == "B X"
    assert contact["on_ground"] is True
    for field in ("registration", "type", "altitude_m", "speed_kn", "heading"):
        assert contact[field] is None


def test_only_ships_of_the_military_type_are_kept(db: Engine) -> None:
    web = FakeFeeds()
    assert fetch(db, web, "ships") == 1
    [contact] = stored(db, "ships")
    assert (contact["id"], contact["name"], contact["country"]) == (
        "275000001",
        "M01 PARAUGS",
        "LV",
    )
    assert (contact["speed_kn"], contact["heading"]) == (12.0, 180)
    assert all(r.headers["digitraffic-user"] == "lv-atlas/test" for r in web.requests)
    assert all("gzip" in r.headers["accept-encoding"] for r in web.requests)


def test_ship_headings_fall_back_to_the_course_only_under_way(db: Engine) -> None:
    web = FakeFeeds()
    web.ships = [ship(275000001), ship(275000002), ship(275000003)]
    web.reports = [
        report(275000001, heading=511),
        report(275000002, heading=511, sog=0.0),
        report(275000003, at=NOW - timedelta(hours=2)),  # silent for too long
    ]
    fetch(db, web, "ships")
    assert [(c["id"], c["heading"]) for c in stored(db, "ships")] == [
        ("275000001", 184),
        ("275000002", None),
    ]


def test_a_refresh_replaces_the_last_picture(db: Engine) -> None:
    web = FakeFeeds()
    fetch(db, web, "aircraft")
    web.planes = [plane(hex="502c01", flight="LAF1")]
    fetch(db, web, "aircraft", NOW + timedelta(minutes=4))
    assert [c["id"] for c in stored(db, "aircraft")] == ["502c01"]
    with Session(db) as session:
        assert session.scalar(select(func.count()).select_from(MilitarySnapshot)) == 1


@pytest.mark.parametrize("planes", ["fail", None, "text"])
def test_a_failed_refresh_keeps_the_last_picture(db: Engine, planes: Any) -> None:
    web = FakeFeeds()
    fetch(db, web, "aircraft")
    web.fail, web.planes = planes == "fail", planes
    assert fetch(db, web, "aircraft", NOW + timedelta(minutes=4)) is None
    assert len(stored(db, "aircraft")) == 1


def test_the_endpoint_serves_positions_with_their_licence(client: TestClient, db: Engine) -> None:
    assert client.get("/api/military/aircraft").status_code == 404  # nothing fetched yet
    assert client.get("/api/military/submarines").status_code == 422
    fetch(db, FakeFeeds(), "aircraft", datetime.now(UTC))
    response = client.get("/api/military/aircraft")
    assert "max-age" in response.headers["cache-control"]
    body = response.json()
    assert (body["source"], body["license"], body["stale"]) == ("adsb.lol", "ODbL 1.0", False)
    assert [c["name"] for c in body["contacts"]] == ["RCH1809"]


def test_old_positions_are_not_shown_as_current(client: TestClient, db: Engine) -> None:
    fetch(db, FakeFeeds(), "aircraft", datetime.now(UTC) - timedelta(minutes=16))
    body = client.get("/api/military/aircraft").json()
    assert body["stale"] is True
    assert body["contacts"] == []


def test_countries_come_from_the_address_blocks() -> None:
    assert country_of_aircraft("502c01") == "LV"
    assert country_of_aircraft("3f1234") == "DE"
    assert country_of_aircraft("~502c01") is None  # not an ICAO address
    assert country_of_aircraft("f00001") is None
    assert country_of_ship(273123456) == "RU"
    assert country_of_ship(2750001) is None  # a coast station, not a ship


def test_the_worker_stays_inside_the_keyless_quota(settings: Settings, db: Engine) -> None:
    eager = settings.model_copy(update={"military_aircraft_seconds": 30})
    job = build_scheduler(eager, db).get_job("military-aircraft")
    assert job is not None
    assert job.trigger.interval.total_seconds() == KEYLESS_AIRCRAFT_SECONDS
    off = settings.model_copy(update={"military_enabled": False})
    assert build_scheduler(off, db).get_job("military-ships") is None
