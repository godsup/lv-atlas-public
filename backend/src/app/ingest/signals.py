"""Other signal sources for the scout (M4), behind one small interface.

Baltic Watch, the owner's monitoring dashboard, will feed the scout through this interface once
it has a backend. Until then its adapter is a stub that returns nothing.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True)
class Signal:
    """Something worth a look: an alert, a spike, a document. Untrusted data, like feeds."""

    source: str
    title: str
    url: str | None
    observed_at: datetime
    summary: str = ""
    lon_lat: tuple[float, float] | None = None


class SignalSource(Protocol):
    name: str

    def fetch(self, since: datetime) -> list[Signal]: ...


class BalticWatchSource:
    """Stub until Baltic Watch has an API (see SPEC §6)."""

    name = "baltic-watch"

    def fetch(self, since: datetime) -> list[Signal]:
        return []
