"""Military planes (adsb.lol) and ships (Fintraffic Digitraffic), as they broadcast themselves.

- **Fetched by the worker** every few minutes. Visitors read our cache, never the provider.
- **Only the latest picture is kept:** each refresh replaces the last one, so the site holds no
  record of anyone's movements.
- **Only received positions:** nothing is extrapolated or estimated (the plane feed's rough
  "rr_lat" guesses are ignored), and old positions are dropped.
- **Sensor data, not reporting:** it is labelled as such and never reaches the newsroom.
- **Untrusted:** the text fields are whatever a radio transmitted, so they are reduced to plain
  characters, and every number is range-checked.

Terms, checked 2026-12-31 (docs/decisions.md):
- adsb.lol: ODbL 1.0, 500 requests a day per address without a key.
- Digitraffic: CC BY 4.0, identify the app in a header, gzip required.
"""

import logging
import math
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

import httpx2 as httpx
from sqlalchemy import Engine
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.military.countries import country_of_aircraft, country_of_ship
from app.models import MilitarySnapshot

log = logging.getLogger(__name__)

type Kind = Literal["aircraft", "ships"]
type Contact = dict[str, Any]

AIRCRAFT_URL = "https://api.adsb.lol/v2/mil"
SHIPS_URL = "https://meri.digitraffic.fi/api/ais/v1"

# Seconds between keyless plane requests: 500 a day is one every 173 s.
KEYLESS_AIRCRAFT_SECONDS = 180

MILITARY_DB_FLAG = 1  # adsb.lol's database flags: bit 0 is "military"
AIS_MILITARY = 35  # AIS ship type "engaged in military operations"
AIRCRAFT_MAX_AGE = timedelta(minutes=2)
SHIP_MAX_AGE = timedelta(minutes=30)
FEET = 0.3048

_UNSAFE = re.compile(r"[^A-Z0-9 ./&'()-]+")


@dataclass(frozen=True)
class Provider:
    """Where a layer comes from: fetch the current contacts, plus the credit its licence needs."""

    name: str
    url: str
    license: str
    license_url: str
    fetch: Callable[[httpx.Client, datetime, str | None], list[Contact]]


def _text(value: Any, limit: int) -> str | None:
    if not isinstance(value, str):
        return None
    return " ".join(_UNSAFE.sub(" ", value.upper()).split())[:limit].strip() or None


def _number(value: Any, low: float, high: float) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value) if math.isfinite(value) and low <= value <= high else None


def _position(lon: Any, lat: Any) -> tuple[float, float] | None:
    x, y = _number(lon, -180, 180), _number(lat, -90, 90)
    # 0,0 is what a receiver without a fix reports.
    return None if x is None or y is None or (x == 0 and y == 0) else (round(x, 4), round(y, 4))


def _heading(value: Any) -> int | None:
    degrees = _number(value, 0, 360)  # AIS sends 511 (heading) or 360 (course) for "unknown"
    return None if degrees is None else round(degrees) % 360


def _rows(value: Any, what: str) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        raise ValueError(f"{what}: expected a list")
    return [row for row in value if isinstance(row, dict)]


def _json_object(response: httpx.Response, what: str) -> dict[str, Any]:
    response.raise_for_status()
    body = response.json()
    if not isinstance(body, dict):
        raise ValueError(f"{what}: expected an object")
    return body


def fetch_aircraft(client: httpx.Client, now: datetime, api_key: str | None) -> list[Contact]:
    headers = {"x-api-key": api_key} if api_key else {}
    body = _json_object(client.get(AIRCRAFT_URL, headers=headers), "adsb.lol")
    contacts = []
    for row in _rows(body.get("ac"), "adsb.lol"):
        address = row.get("hex")
        flags = row.get("dbFlags")
        position = _position(row.get("lon"), row.get("lat"))
        age = _number(row.get("seen_pos"), 0, AIRCRAFT_MAX_AGE.total_seconds())
        if (
            not isinstance(address, str)
            or not re.fullmatch(r"~?[0-9a-f]{6}", address)
            or not isinstance(flags, int)
            or not flags & MILITARY_DB_FLAG
            or position is None
            or age is None
        ):
            continue
        on_ground = row.get("alt_baro") == "ground"
        feet = _number(row.get("alt_baro"), -2_000, 100_000)
        speed = _number(row.get("gs"), 0, 3_000)
        contacts.append(
            {
                "id": address,
                "name": _text(row.get("flight"), 10),
                "registration": _text(row.get("r"), 12),
                "type": _text(row.get("t"), 4),
                "country": country_of_aircraft(address),
                "lon": position[0],
                "lat": position[1],
                "altitude_m": None if feet is None else round(max(feet, 0) * FEET),
                "on_ground": on_ground,
                "speed_kn": None if speed is None else round(speed, 1),
                "heading": _heading(row.get("track")),
                "seen_at": (now - timedelta(seconds=age)).isoformat(),
            }
        )
    return contacts


def fetch_ships(client: httpx.Client, now: datetime, _api_key: str | None) -> list[Contact]:
    # Digitraffic asks callers to name their app; the name is the one we send everywhere.
    headers = {"Digitraffic-User": str(client.headers.get("User-Agent", "lv-atlas"))}
    listing = client.get(f"{SHIPS_URL}/vessels", headers=headers)
    listing.raise_for_status()
    ships = {
        row["mmsi"]: row
        for row in _rows(listing.json(), "digitraffic vessels")
        if row.get("shipType") == AIS_MILITARY and isinstance(row.get("mmsi"), int)
    }
    if not ships:
        return []
    body = _json_object(
        client.get(f"{SHIPS_URL}/locations", headers=headers), "digitraffic locations"
    )
    contacts = []
    for feature in _rows(body.get("features"), "digitraffic locations"):
        mmsi = feature.get("mmsi")
        if not isinstance(mmsi, int) or mmsi not in ships:
            continue
        ship = ships[mmsi]
        geometry, report = feature.get("geometry"), feature.get("properties")
        if not isinstance(geometry, dict) or not isinstance(report, dict):
            continue
        point = geometry.get("coordinates")
        position = _position(*point[:2]) if isinstance(point, list) and len(point) >= 2 else None
        # Milliseconds; the upper bound allows a little clock difference.
        newest = (now + timedelta(minutes=5)).timestamp() * 1000
        oldest = (now - SHIP_MAX_AGE).timestamp() * 1000
        seen = _number(report.get("timestampExternal"), oldest, newest)
        if position is None or seen is None:
            continue
        speed = _number(report.get("sog"), 0, 100)  # 102.3 means "not available"
        # A ship at rest has no course worth drawing, only the way its bow points.
        heading = _heading(report.get("heading"))
        if heading is None and speed is not None and speed >= 0.5 and report.get("cog") != 360:
            heading = _heading(report.get("cog"))
        contacts.append(
            {
                "id": str(mmsi),
                "name": _text(ship.get("name"), 20),
                "registration": _text(ship.get("callSign"), 7),
                "type": None,
                "country": country_of_ship(mmsi),
                "lon": position[0],
                "lat": position[1],
                "altitude_m": None,
                "on_ground": False,
                "speed_kn": speed,
                "heading": heading,
                "seen_at": datetime.fromtimestamp(seen / 1000, UTC).isoformat(),
            }
        )
    return contacts


PROVIDERS: dict[Kind, Provider] = {
    "aircraft": Provider(
        name="adsb.lol",
        url="https://www.adsb.lol/",
        license="ODbL 1.0",
        license_url="https://opendatacommons.org/licenses/odbl/1-0/",
        fetch=fetch_aircraft,
    ),
    "ships": Provider(
        name="Fintraffic / digitraffic.fi",
        url="https://www.digitraffic.fi/en/marine-traffic/",
        license="CC BY 4.0",
        license_url="https://creativecommons.org/licenses/by/4.0/",
        fetch=fetch_ships,
    ),
}


def refresh(
    engine: Engine, client: httpx.Client, kind: Kind, now: datetime, api_key: str | None = None
) -> int | None:
    """Replace the stored picture; returns how many contacts it has.

    On failure (None) the last one stays, and the API stops showing it once it is too old.
    """
    try:
        contacts = PROVIDERS[kind].fetch(client, now, api_key)
    except (httpx.HTTPError, ValueError) as error:
        log.warning("military %s refresh failed: %s", kind, error)
        return None
    values = {"fetched_at": now, "contacts": contacts}
    stmt = insert(MilitarySnapshot).values(kind=kind, **values)
    with Session(engine) as session, session.begin():
        session.execute(stmt.on_conflict_do_update(index_elements=["kind"], set_=values))
    return len(contacts)
