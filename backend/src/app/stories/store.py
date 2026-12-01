"""Store a bundle of stories, after the hard rules pass.

Outlets are matched by name and sources by URL, so loading the same bundle twice updates rather
than duplicates. A story is replaced as a whole when its slug already exists.
"""

import json
from datetime import UTC, datetime

from geoalchemy2.functions import ST_GeomFromGeoJSON, ST_SetSRID
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Claim,
    CoreSentence,
    Correction,
    Coverage,
    Outlet,
    PictureItem,
    Quote,
    Source,
    Story,
)
from app.stories.draft import Bundle, StoryDraft
from app.stories.rules import Problem, check_bundle_references, check_story


class StoryRuleError(ValueError):
    """The bundle broke at least one hard rule; nothing was stored."""

    def __init__(self, problems: list[tuple[str, Problem]]) -> None:
        self.problems = problems
        lines = [f"{slug}: {problem}" for slug, problem in problems]
        super().__init__("story rules failed:\n" + "\n".join(lines))


def check_bundle(bundle: Bundle) -> list[tuple[str, Problem]]:
    """Every problem in the bundle, labelled with the story it belongs to ("" for bundle-wide)."""
    problems = [
        ("", problem) for problem in check_bundle_references(bundle.sources, bundle.outlets)
    ]
    sources = {source.key: source for source in bundle.sources}
    outlets = {outlet.key: outlet for outlet in bundle.outlets}
    for story in bundle.stories:
        problems += [(story.slug, problem) for problem in check_story(story, sources, outlets)]
    return problems


def save_bundle(session: Session, bundle: Bundle) -> list[Story]:
    """Check the whole bundle, then store it. Raises StoryRuleError if any rule fails."""
    problems = check_bundle(bundle)
    if problems:
        raise StoryRuleError(problems)

    outlets: dict[str, Outlet] = {}
    for outlet_draft in bundle.outlets:
        outlet = session.scalar(select(Outlet).where(Outlet.name == outlet_draft.name)) or Outlet()
        outlet.name = outlet_draft.name
        outlet.url = str(outlet_draft.url)
        if outlet_draft.owner is not None:  # never wipe an owner the admin verified
            outlet.owner = outlet_draft.owner
        outlet.language = outlet_draft.language
        outlet.leaning_note = outlet_draft.leaning_note
        session.add(outlet)
        outlets[outlet_draft.key] = outlet

    sources: dict[str, Source] = {}
    for draft in bundle.sources:
        url = str(draft.url)
        source = session.scalar(select(Source).where(Source.url == url)) or Source(url=url)
        source.title = draft.title
        source.kind = draft.kind
        source.publisher = draft.publisher
        source.outlet = outlets[draft.outlet] if draft.outlet else None
        source.published_on = draft.published_on
        session.add(source)
        sources[draft.key] = source

    stored = [_save_story(session, draft, sources) for draft in bundle.stories]
    session.flush()
    return stored


def _save_story(session: Session, draft: StoryDraft, sources: dict[str, Source]) -> Story:
    existing = session.scalar(select(Story).where(Story.slug == draft.slug))
    if existing is not None:
        session.delete(existing)
        session.flush()

    story = Story(
        slug=draft.slug,
        status=draft.status,
        is_sample=draft.is_sample,
        headline=draft.headline,
        place_name=draft.place_name,
        location=ST_SetSRID(ST_GeomFromGeoJSON(json.dumps(draft.location.model_dump())), 4326),
        published_at=draft.published_at,
        updated_at=draft.updated_at or draft.published_at or datetime.now(UTC),
    )

    claims: dict[str, Claim] = {}
    for position, claim_draft in enumerate(draft.claims):
        claim = Claim(
            position=position,
            text=claim_draft.text,
            status=claim_draft.status,
            sources=[sources[key] for key in claim_draft.sources],
        )
        claims[claim_draft.key] = claim
        story.claims.append(claim)

    story.sentences = [
        CoreSentence(
            position=position,
            text=sentence.text,
            claims=[claims[key] for key in sentence.claims],
        )
        for position, sentence in enumerate(draft.sentences)
    ]
    story.quotes = [
        Quote(
            position=position,
            speaker=quote.speaker,
            speaker_role=quote.speaker_role,
            text=quote.text,
            language=quote.language,
            translation=quote.translation,
            source=sources[quote.source],
        )
        for position, quote in enumerate(draft.quotes)
    ]
    story.picture = [
        PictureItem(
            position=position,
            kind=item.kind,
            text=item.text,
            sources=[sources[key] for key in item.sources],
        )
        for position, item in enumerate(draft.picture)
    ]
    story.coverage = [
        Coverage(position=position, source=sources[item.source], framing=item.framing)
        for position, item in enumerate(draft.coverage)
    ]
    story.corrections = [
        Correction(
            corrected_at=correction.corrected_at,
            what_was_wrong=correction.what_was_wrong,
            what_changed=correction.what_changed,
        )
        for correction in draft.corrections
    ]
    session.add(story)
    return story
