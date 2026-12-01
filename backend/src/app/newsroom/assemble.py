"""Turning the writer's answer into a story bundle, with everything factual filled in by code.

The writer names sources by id and quotes by the extractor's id. Here those become real source
records (address, title, outlet and owner from the database, kind from the primary-document
allowlist) and the quote's exact wording from the fact sheet. Anything the writer cites that
doesn't exist becomes a problem, never a guess.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from app.ingest.geocode import place_by_id, propose_place
from app.models import Candidate, FeedItem, Outlet, SourceText
from app.newsroom.schemas import FactSheet, WriterOutput
from app.newsroom.sources import is_primary, primary_domains
from app.stories.draft import (
    Bundle,
    ClaimDraft,
    CoverageDraft,
    OutletDraft,
    PictureDraft,
    QuoteDraft,
    SentenceDraft,
    SourceDraft,
    StoryDraft,
)
from app.stories.rules import Problem

# Used only so an unpinned draft can be previewed; such a draft can't be published.
LATVIA_CENTRE = (24.6, 56.9)

_TRANSLIT = str.maketrans({"ā": "a", "č": "c", "ē": "e", "ģ": "g", "ī": "i", "ķ": "k",
                           "ļ": "l", "ņ": "n", "š": "s", "ū": "u", "ž": "z"})  # fmt: skip


def slugify(text: str, suffix: str) -> str:
    plain = unicodedata.normalize("NFKD", text.casefold().translate(_TRANSLIT))
    plain = plain.encode("ascii", "ignore").decode()
    words = re.findall(r"[a-z0-9]+", plain)[:8]
    return "-".join([*words, suffix]) if words else f"stasts-{suffix}"


@dataclass
class Assembled:
    bundle: Bundle
    problems: list[Problem] = field(default_factory=list)
    # Source key -> the fetched text behind it, for the text-based checks.
    texts: dict[str, SourceText] = field(default_factory=dict)


def source_key(source: SourceText) -> str:
    return f"s{source.id}"


def _parse_source_id(value: str) -> int | None:
    match = re.fullmatch(r"[Ss](\d+)", value.strip())
    return int(match.group(1)) if match else None


def candidate_location(
    session: Session, candidate: Candidate, facts: FactSheet | None
) -> tuple[tuple[float, float], dict[str, str]] | None:
    """The admin's pin, else the extractor's place, else the most common place in the cluster."""
    if candidate.pin:
        return (
            (float(candidate.pin["lon"]), float(candidate.pin["lat"])),
            dict(candidate.pin["name"]),
        )
    if facts and facts.place:
        proposal = propose_place(facts.place, "")
        if proposal:
            return proposal.place.point, {
                "lv": proposal.place.name["lv"],
                "en": proposal.place.name.get("en", proposal.place.name["lv"]),
            }
    if candidate.cluster_id is not None:
        ids = [
            item.place_id
            for item in session.query(FeedItem).filter(FeedItem.cluster_id == candidate.cluster_id)
            if item.place_id and not (item.place_note or "").startswith("no place")
        ]
        if ids:
            place = place_by_id(max(set(ids), key=ids.count))
            if place:
                return place.point, {"lv": place.name["lv"], "en": place.name.get("en", "")}
    return None


def assemble(
    session: Session, candidate: Candidate, now: datetime, *, slug: str | None = None
) -> Assembled:
    if candidate.facts is None or candidate.draft is None:
        raise ValueError("candidate has no fact sheet or draft yet")
    facts = FactSheet.model_validate(candidate.facts)
    written = WriterOutput.model_validate(candidate.draft)
    problems: list[Problem] = []
    domains = primary_domains(session)

    available = {source_key(source): source for source in candidate.sources}
    used: dict[str, SourceText] = {}

    def resolve(ids: list[str], where: str) -> list[str]:
        keys = []
        for raw in ids:
            number = _parse_source_id(raw)
            key = f"s{number}" if number is not None else raw
            source = available.get(key)
            if source is None:
                problems.append(Problem("unknown-source", where, raw))
                continue
            used[key] = source
            keys.append(key)
        return keys

    claims = [
        ClaimDraft(
            key=claim.key,
            text=claim.text.model_dump(),
            status=claim.status,
            sources=resolve(claim.sources, f"claims[{i}]"),
        )
        for i, claim in enumerate(written.claims)
    ]
    quotes_by_id = {quote.id: quote for quote in facts.quotes}
    quotes = []
    for i, chosen in enumerate(written.quotes):
        original = quotes_by_id.get(chosen.quote)
        if original is None:
            problems.append(Problem("unknown-quote", f"quotes[{i}]", chosen.quote))
            continue
        keys = resolve([original.source], f"quotes[{i}]")
        if not keys:
            continue
        quotes.append(
            QuoteDraft(
                speaker=original.speaker,
                speaker_role=chosen.speaker_role.model_dump(),
                text=original.text,  # the extractor's copy, which is checked verbatim below
                language=original.language,
                translation=chosen.translation.model_dump() if chosen.translation else None,
                source=keys[0],
            )
        )
    picture = [
        PictureDraft(
            kind=item.kind, text=item.text.model_dump(), sources=resolve(item.sources, "picture")
        )
        for item in written.picture
    ]
    coverage = []
    for i, item in enumerate(written.coverage):
        keys = resolve([item.source], f"coverage[{i}]")
        if keys:
            coverage.append(CoverageDraft(source=keys[0], framing=item.framing.model_dump()))

    outlets: dict[int, Outlet] = {}
    source_drafts = []
    for key, source in used.items():
        if source.outlet is not None:
            outlets[source.outlet.id] = source.outlet
        if source.kind == "primary_document" or is_primary(source.url, domains):
            kind = "primary_document"
        elif source.outlet is not None:
            kind = "article"
        else:
            kind = "statement"
        try:
            source_drafts.append(
                SourceDraft(
                    key=key,
                    url=source.url,
                    title=(source.title or source.url)[:500],
                    kind=kind,
                    outlet=f"o{source.outlet.id}" if kind == "article" and source.outlet else None,
                    publisher=None if kind == "article" else _host(source.url),
                )
            )
        except ValueError:
            # A pasted text has no public address, so it can't back anything published.
            problems.append(Problem("source-not-public", f"sources[{key}]", source.url))

    outlet_drafts = [
        OutletDraft(
            key=f"o{outlet.id}",
            name=outlet.name,
            url=outlet.url,
            owner=outlet.owner,
            language=outlet.language,
        )
        for outlet in outlets.values()
    ]

    location = candidate_location(session, candidate, facts)
    if location is None:
        problems.append(Problem("missing-location", "location", "set a pin in the review queue"))
        point, place_name = LATVIA_CENTRE, {"lv": "Latvija", "en": "Latvia"}
    else:
        point, place_name = location
        place_name = {**place_name}
        place_name.setdefault("en", place_name["lv"])

    story = StoryDraft.model_validate(
        {
            "slug": slug or slugify(written.headline.lv, str(candidate.id)),
            "status": "published",
            "published_at": now,
            "updated_at": now,
            "headline": written.headline.model_dump(),
            "place_name": written.place_name.model_dump() if candidate.pin is None else place_name,
            "location": {"type": "Point", "coordinates": point},
            "sentences": [
                SentenceDraft(text=s.text.model_dump(), claims=s.claims) for s in written.sentences
            ],
            "claims": claims,
            "quotes": quotes,
            "picture": picture,
            "coverage": coverage,
        }
    )
    bundle = Bundle(
        outlets=outlet_drafts,
        sources=source_drafts,
        stories=[story],
    )
    return Assembled(bundle=bundle, problems=problems, texts=used)


def _host(url: str) -> str:
    from urllib.parse import urlsplit

    return (urlsplit(url).hostname or url).removeprefix("www.")[:200]


def problems_json(problems: list[Problem]) -> list[dict[str, Any]]:
    return [{"rule": p.rule, "where": p.where, "detail": p.detail} for p in problems]
