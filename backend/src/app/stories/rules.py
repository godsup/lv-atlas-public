"""The hard rules for a story, checked by plain code (SPEC §5).

Any problem blocks the story: it can't be stored as published. These checks run on every story
before it is saved, whoever or whatever wrote it. Two rules need the fetched source text and
arrive with ingestion and the agent newsroom (M3/M4): quotes found verbatim in their source, and
no long verbatim overlap with source articles. Here, every quote must at least name a known
source.
"""

from collections import Counter
from dataclasses import dataclass

from app.stories.draft import (
    Localized,
    OutletDraft,
    PointLocation,
    SourceDraft,
    StoryDraft,
)

REQUIRED_LANGUAGES = ("lv", "en")
COVERAGE_MIN, COVERAGE_MAX = 2, 3
PICTURE_PARTS = ("criticism", "response", "documents")


@dataclass(frozen=True)
class Problem:
    rule: str  # stable code, e.g. "confirmed-without-support"
    where: str  # which part of the story, e.g. "claims[2]"
    detail: str

    def __str__(self) -> str:
        return f"{self.where}: {self.rule} ({self.detail})"


def is_confirmable(sources: list[SourceDraft], outlets: dict[str, OutletDraft]) -> bool:
    """`confirmed` needs a primary document, or articles from at least two different owners.

    Statements don't count towards independence: they come from a party with an interest. Nor
    do outlets whose owner hasn't been verified: they might share an owner with the other one.
    """
    if any(source.kind == "primary_document" for source in sources):
        return True
    owners = set()
    for source in sources:
        if source.kind != "article" or source.outlet not in outlets:
            continue
        owner = outlets[source.outlet].owner
        if owner and owner.strip():
            owners.add(owner.strip().casefold())
    return len(owners) >= 2


def check_story(
    story: StoryDraft,
    sources: dict[str, SourceDraft],
    outlets: dict[str, OutletDraft],
) -> list[Problem]:
    problems: list[Problem] = []

    def need_languages(text: Localized | None, where: str) -> None:
        if text is None:
            return
        for language in REQUIRED_LANGUAGES:
            if not text.get(language, "").strip():
                problems.append(Problem("missing-language", where, f"no '{language}' text"))

    def known_sources(keys: list[str], where: str) -> list[SourceDraft]:
        found = []
        for key in keys:
            if key in sources:
                found.append(sources[key])
            else:
                problems.append(Problem("unknown-source", where, key))
        return found

    need_languages(story.headline, "headline")
    need_languages(story.place_name, "place_name")
    _check_location(story, problems)

    if story.status == "published" and story.published_at is None:
        problems.append(Problem("missing-date", "published_at", "published without a date"))

    # Claims: each has sources, and "confirmed" must be earned.
    claim_keys = Counter(claim.key for claim in story.claims)
    for key, count in claim_keys.items():
        if count > 1:
            problems.append(Problem("duplicate-claim", "claims", key))
    for i, claim in enumerate(story.claims):
        where = f"claims[{i}]"
        need_languages(claim.text, where)
        cited = known_sources(claim.sources, where)
        if not claim.sources:
            problems.append(Problem("claim-without-source", where, claim.key))
        elif claim.status == "confirmed" and not is_confirmable(cited, outlets):
            problems.append(
                Problem(
                    "confirmed-without-support",
                    where,
                    f"{claim.key}: needs a primary document or two outlets with different, "
                    "verified owners",
                )
            )

    # Neutral core: every sentence is tied to at least one claim. Unsourced means cut.
    if not story.sentences:
        problems.append(Problem("empty-core", "sentences", "the neutral core has no sentences"))
    for i, sentence in enumerate(story.sentences):
        where = f"sentences[{i}]"
        need_languages(sentence.text, where)
        if not sentence.claims:
            problems.append(Problem("unsourced-sentence", where, "cut it or tie it to a claim"))
        for key in sentence.claims:
            if key not in claim_keys:
                problems.append(Problem("unknown-claim", where, key))

    # Quotes: verbatim text with a known source; translations complete if given.
    for i, quote in enumerate(story.quotes):
        where = f"quotes[{i}]"
        if not quote.text.strip():
            problems.append(Problem("empty-quote", where, quote.speaker))
        known_sources([quote.source], where)
        need_languages(quote.speaker_role, where)

    # The full picture: all three parts or none, each part sourced.
    if story.picture:
        present = {item.kind for item in story.picture}
        for part in PICTURE_PARTS:
            if part not in present:
                problems.append(Problem("incomplete-picture", "picture", f"missing '{part}'"))
        for i, item in enumerate(story.picture):
            where = f"picture[{i}]"
            need_languages(item.text, where)
            if not item.sources:
                problems.append(Problem("picture-without-source", where, item.kind))
            known_sources(item.sources, where)

    # How it was covered: 2-3 articles from different outlets, framing in our own words.
    if story.status == "published" and not COVERAGE_MIN <= len(story.coverage) <= COVERAGE_MAX:
        problems.append(
            Problem(
                "coverage-count",
                "coverage",
                f"{len(story.coverage)} outlets, needs {COVERAGE_MIN}-{COVERAGE_MAX}",
            )
        )
    seen_outlets: set[str] = set()
    for i, covered in enumerate(story.coverage):
        where = f"coverage[{i}]"
        need_languages(covered.framing, where)
        for source in known_sources([covered.source], where):
            if source.kind != "article" or source.outlet is None:
                problems.append(Problem("coverage-not-article", where, source.key))
            elif source.outlet in seen_outlets:
                problems.append(Problem("coverage-same-outlet", where, source.outlet))
            else:
                seen_outlets.add(source.outlet)

    for i, correction in enumerate(story.corrections):
        need_languages(correction.what_was_wrong, f"corrections[{i}]")
        need_languages(correction.what_changed, f"corrections[{i}]")

    return problems


def _check_location(story: StoryDraft, problems: list[Problem]) -> None:
    location = story.location
    points: list[tuple[float, float]]
    if isinstance(location, PointLocation):
        points = [location.coordinates]
    else:
        points = [point for ring in location.coordinates for point in ring]
        for ring in location.coordinates:
            if len(ring) < 4 or ring[0] != ring[-1]:
                problems.append(Problem("bad-location", "location", "rings must be closed"))
    for longitude, latitude in points:
        if not (-180 <= longitude <= 180 and -90 <= latitude <= 90):
            problems.append(
                Problem("bad-location", "location", f"({longitude}, {latitude}) out of range")
            )


def check_bundle_references(
    sources: list[SourceDraft], outlets: list[OutletDraft]
) -> list[Problem]:
    """Bundle-level checks: unique keys, and every article names a known outlet."""
    problems: list[Problem] = []
    for kind, keys in (
        ("outlet", [outlet.key for outlet in outlets]),
        ("source", [source.key for source in sources]),
    ):
        for key, count in Counter(keys).items():
            if count > 1:
                problems.append(Problem(f"duplicate-{kind}", f"{kind}s", key))
    outlet_keys = {outlet.key for outlet in outlets}
    for source in sources:
        if source.kind == "article" and source.outlet not in outlet_keys:
            problems.append(
                Problem("article-without-outlet", f"sources[{source.key}]", str(source.outlet))
            )
    return problems
