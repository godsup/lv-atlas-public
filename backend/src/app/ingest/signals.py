"""Other signal sources for the scout, behind one small interface.

Baltic Watch, the owner's monitoring dashboard, feeds the scout through this interface. Until
its backend exists, BALTIC_WATCH_URL is unset and the adapter returns nothing. When set, the URL
must answer GET with JSON in this shape (everything but `title` and `observed_at` optional):

    {"signals": [{"title": "GPS jamming over Kurzeme", "observed_at": "2026-12-02T10:00:00Z",
                  "url": "https://...", "summary": "...", "kind": "gps_jamming",
                  "lon": 21.5, "lat": 57.0}]}

Signals are untrusted data, like feeds: validated here, size-limited, wrapped for the model,
and never shown on the site as they are.
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

import httpx2 as httpx
from pydantic import AwareDatetime, BaseModel, Field, ValidationError

log = logging.getLogger(__name__)

MAX_SIGNALS = 200
MAX_BYTES = 1_000_000


@dataclass(frozen=True)
class Signal:
    """Something worth a look: an alert, a spike, a document. Untrusted data, like feeds."""

    source: str
    title: str
    url: str | None
    observed_at: datetime
    summary: str = ""
    kind: str = ""
    lon_lat: tuple[float, float] | None = None


class SignalSource(Protocol):
    name: str

    def fetch(self, since: datetime) -> list[Signal]: ...


class _SignalIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    observed_at: AwareDatetime
    url: str | None = Field(default=None, max_length=2000)
    summary: str = Field(default="", max_length=1000)
    kind: str = Field(default="", max_length=60)
    lon: float | None = Field(default=None, ge=-180, le=180)
    lat: float | None = Field(default=None, ge=-90, le=90)


class _Payload(BaseModel):
    signals: list[_SignalIn] = Field(max_length=MAX_SIGNALS)


class BalticWatchSource:
    """Baltic Watch over HTTP. Without a URL it is the stub: no signals."""

    name = "baltic-watch"

    def __init__(self, url: str | None, client: httpx.Client | None = None) -> None:
        self.url = url
        self.client = client

    def fetch(self, since: datetime) -> list[Signal]:
        if not self.url:
            return []
        client = self.client or httpx.Client(timeout=15)
        try:
            response = client.get(self.url, headers={"Accept": "application/json"})
            if response.status_code != 200 or len(response.content) > MAX_BYTES:
                log.warning("Baltic Watch answered %s; no signals used", response.status_code)
                return []
            payload = _Payload.model_validate_json(response.content)
        except (httpx.HTTPError, ValidationError) as error:
            log.warning("Baltic Watch signals unusable: %s", error)
            return []
        finally:
            if self.client is None:
                client.close()
        return [
            Signal(
                source=self.name,
                title=item.title,
                url=item.url if item.url and item.url.startswith(("https://", "http://")) else None,
                observed_at=item.observed_at,
                summary=item.summary,
                kind=item.kind,
                lon_lat=(item.lon, item.lat)
                if item.lon is not None and item.lat is not None
                else None,
            )
            for item in payload.signals
            if item.observed_at >= since
        ]


def gather(sources: Sequence[SignalSource], since: datetime) -> list[Signal]:
    """Signals from every source; one failing source never stops the others."""
    found: list[Signal] = []
    for source in sources:
        try:
            found += source.fetch(since)
        except Exception:  # an adapter bug must not stop the scout
            log.exception("signal source %s failed", source.name)
    return sorted(found, key=lambda s: s.observed_at, reverse=True)[:50]
