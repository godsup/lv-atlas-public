"""Proposing a map pin for a feed item from the Latvian place names it mentions.

The gazetteer (places.json) comes from Wikidata (CC0): the state cities, towns,
municipalities, villages over 2,000 people and historical regions of Latvia, with names in
Latvian, English and Russian.

Latvian and Russian names change their endings (Rīga, Rīgā, Rīgas; Рига, Риге), so each name
becomes a pattern: its stem plus a short ending. Names are matched case-sensitively, so
"Jūrmala" the city isn't confused with "jūrmala", the seaside.

This only proposes a pin. The extractor (M4) can propose a better one, and the admin moves it
in the review queue. When nothing matches but a national institution does (Saeima, the
Cabinet), the proposal is Riga, and the note says why.
"""

import json
import re
from dataclasses import dataclass
from functools import cache
from importlib.resources import files

type LngLat = tuple[float, float]

# More specific places win when a text names several.
_PRIORITY = {"state_city": 3, "town": 3, "village": 3, "municipality": 2, "region": 1}
_LV_ENDING = re.compile(r"(?:s|[aeiuāēīū]s?|[aeiuāēīū]?)$")
_RU_ENDING = re.compile(r"[аяеёоыиийьу]+$")
RIGA_ID = "Q1773"

_INSTITUTIONS = re.compile(
    r"(?<!\w)(?:Saeim\w{0,3}|Ministru\s+kabinet\w{0,3}|Valsts\s+prezident\w{0,3}"
    r"|Сейм\w{0,3}|Кабинет\w{0,3}\s+министров)(?!\w)"
)


@dataclass(frozen=True)
class Place:
    id: str
    kind: str
    name: dict[str, str]
    point: LngLat


@dataclass(frozen=True)
class Proposal:
    place: Place
    note: str


def _word_pattern(word: str, language: str) -> str:
    if language == "en":
        return re.escape(word) + r"(?:'s)?"
    ending = _RU_ENDING if language == "ru" else _LV_ENDING
    stem = ending.sub("", word, count=1) or word
    if len(stem) < 3:
        stem = word[:3] if len(word) >= 3 else word
    # Short stems get short endings, so "Ape" doesn't swallow longer words.
    extra = 2 if len(stem) < 4 else 3 if len(stem) < 6 else 4
    return re.escape(stem) + rf"\w{{0,{extra}}}"


def name_pattern(name: str, language: str) -> re.Pattern[str]:
    words = name.split()
    body = r"\s+".join(_word_pattern(word, language) for word in words)
    return re.compile(rf"(?<!\w){body}(?!\w)")


@cache
def gazetteer() -> tuple[tuple[Place, tuple[re.Pattern[str], ...]], ...]:
    raw = json.loads(files("app.ingest").joinpath("places.json").read_text(encoding="utf-8"))
    entries = []
    for item in raw["places"]:
        place = Place(
            id=item["id"],
            kind=item["kind"],
            name=item["name"],
            point=(item["point"][0], item["point"][1]),
        )
        compiled = (name_pattern(name, language) for language, name in place.name.items())
        patterns = tuple({pattern.pattern: pattern for pattern in compiled}.values())
        entries.append((place, patterns))
    return tuple(entries)


def place_by_id(place_id: str) -> Place | None:
    return next((place for place, _ in gazetteer() if place.id == place_id), None)


@dataclass
class _Hits:
    place: Place
    in_title: int = 0
    in_text: int = 0
    first: int = 0


def _matches(text: str, offset: int) -> list[tuple[int, int, Place]]:
    found: list[tuple[int, int, Place]] = []
    for place, patterns in gazetteer():
        for pattern in patterns:
            found.extend(
                (offset + m.start(), offset + m.end(), place) for m in pattern.finditer(text)
            )
    # Where matches overlap ("Ogres novadā" holds "Ogres"), keep the longest.
    found.sort(key=lambda m: (m[0], -(m[1] - m[0])))
    kept: list[tuple[int, int, Place]] = []
    for match in found:
        if kept and match[0] < kept[-1][1]:
            continue
        kept.append(match)
    return kept


def propose_place(title: str, summary: str) -> Proposal | None:
    hits: dict[str, _Hits] = {}
    for position, (start, _end, place) in enumerate(
        [*_matches(title, 0), *_matches(summary, len(title) + 1)]
    ):
        entry = hits.setdefault(place.id, _Hits(place, first=position))
        if start < len(title):
            entry.in_title += 1
        else:
            entry.in_text += 1

    if hits:
        best = max(
            hits.values(),
            key=lambda h: (
                h.in_title > 0,
                _PRIORITY[h.place.kind],
                h.in_title + h.in_text,
                -h.first,
            ),
        )
        where = "headline" if best.in_title else "summary"
        return Proposal(best.place, f"{where} names {best.place.name['lv']}")

    institution = _INSTITUTIONS.search(f"{title}\n{summary}")
    riga = place_by_id(RIGA_ID)
    if institution and riga:
        return Proposal(riga, f"no place named; national institution ({institution.group(0)})")
    return None
