"""Public story API: pins for the globe, a full story, and the corrections page.

Only published stories are ever returned. Text comes in every stored language at once; the
frontend picks the one it shows.
"""

import json
from collections.abc import Iterator
from datetime import date, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy import Engine, Select, func, select
from sqlalchemy.orm import Session, selectinload

from app.models import Claim, CoreSentence, Correction, PictureItem, Source, Story

router = APIRouter(tags=["stories"])

type Localized = dict[str, str]


class StorySummary(BaseModel):
    slug: str
    headline: Localized
    place_name: Localized
    pin: tuple[float, float]  # longitude, latitude: a point, or a point inside the area
    area: dict[str, Any] | None  # GeoJSON polygon when the story covers an area
    published_at: datetime
    updated_at: datetime
    is_sample: bool
    corrected: bool


class SourceOut(BaseModel):
    id: int
    url: str
    title: str
    kind: Literal["article", "primary_document", "statement"]
    outlet: str | None
    publisher: str | None
    published_on: date | None


class ClaimOut(BaseModel):
    id: int
    text: Localized
    status: Literal["confirmed", "claimed"]
    source_ids: list[int]


class SentenceOut(BaseModel):
    text: Localized
    claim_ids: list[int]
    # The weakest status among its claims: one merely claimed claim makes the sentence claimed.
    status: Literal["confirmed", "claimed"]


class QuoteOut(BaseModel):
    speaker: str
    speaker_role: Localized | None
    text: str
    language: str
    translation: Localized | None
    source_id: int


class PictureOut(BaseModel):
    kind: Literal["criticism", "response", "documents"]
    text: Localized
    source_ids: list[int]


class CoverageOut(BaseModel):
    outlet: str
    framing: Localized
    source_id: int


class CorrectionOut(BaseModel):
    corrected_at: datetime
    what_was_wrong: Localized
    what_changed: Localized


class StoryDetail(StorySummary):
    sentences: list[SentenceOut]
    claims: list[ClaimOut]
    quotes: list[QuoteOut]
    picture: list[PictureOut]
    coverage: list[CoverageOut]
    sources: list[SourceOut]
    corrections: list[CorrectionOut]


class CorrectionEntry(CorrectionOut):
    story_slug: str
    story_headline: Localized


def get_session(request: Request) -> Iterator[Session]:
    engine: Engine = request.app.state.engine
    with Session(engine) as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]


def _published() -> Select[Story, str, str]:
    return (
        select(
            Story,
            func.ST_AsGeoJSON(Story.location),
            func.ST_AsGeoJSON(func.ST_PointOnSurface(Story.location)),
        )
        .where(Story.status == "published")
        .options(selectinload(Story.corrections))
    )


def _summary_fields(story: Story, location: str, pin: str) -> dict[str, Any]:
    geometry = json.loads(location)
    longitude, latitude = json.loads(pin)["coordinates"][:2]
    if story.published_at is None:  # a DB check rules this out for published stories
        raise ValueError(f"published story {story.slug} has no publish date")
    return {
        "slug": story.slug,
        "headline": story.headline,
        "place_name": story.place_name,
        "pin": (longitude, latitude),
        "area": None if geometry["type"] == "Point" else geometry,
        "published_at": story.published_at,
        "updated_at": story.updated_at,
        "is_sample": story.is_sample,
        "corrected": bool(story.corrections),
    }


@router.get("/stories", response_model=list[StorySummary])
def list_stories(session: SessionDep) -> list[StorySummary]:
    """Every published story, newest first. The globe filters them to the view itself."""
    rows = session.execute(_published().order_by(Story.published_at.desc(), Story.id)).all()
    return [StorySummary(**_summary_fields(*row)) for row in rows]


@router.get("/stories/{slug}", response_model=StoryDetail)
def get_story(slug: str, session: SessionDep) -> StoryDetail:
    query = (
        _published()
        .where(Story.slug == slug)
        .options(
            selectinload(Story.sentences).selectinload(CoreSentence.claims),
            selectinload(Story.claims).selectinload(Claim.sources).selectinload(Source.outlet),
            selectinload(Story.quotes),
            selectinload(Story.picture).selectinload(PictureItem.sources),
            selectinload(Story.coverage),
        )
    )
    row = session.execute(query).first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "story not found")
    story, location, pin = row

    # The sources list, in the order the story first cites them.
    cited: dict[int, Source] = {}
    for claim in story.claims:
        for source in claim.sources:
            cited.setdefault(source.id, source)
    for quote in story.quotes:
        cited.setdefault(quote.source.id, quote.source)
    for item in story.picture:
        for source in item.sources:
            cited.setdefault(source.id, source)
    for coverage in story.coverage:
        cited.setdefault(coverage.source.id, coverage.source)

    return StoryDetail(
        **_summary_fields(story, location, pin),
        sentences=[
            SentenceOut(
                text=sentence.text,
                claim_ids=[claim.id for claim in sentence.claims],
                status="confirmed"
                if all(claim.status == "confirmed" for claim in sentence.claims)
                else "claimed",
            )
            for sentence in story.sentences
        ],
        claims=[
            ClaimOut(
                id=claim.id,
                text=claim.text,
                status=claim.status,
                source_ids=[source.id for source in claim.sources],
            )
            for claim in story.claims
        ],
        quotes=[
            QuoteOut(
                speaker=quote.speaker,
                speaker_role=quote.speaker_role,
                text=quote.text,
                language=quote.language,
                translation=quote.translation,
                source_id=quote.source_id,
            )
            for quote in story.quotes
        ],
        picture=[
            PictureOut(
                kind=item.kind,
                text=item.text,
                source_ids=[source.id for source in item.sources],
            )
            for item in story.picture
        ],
        coverage=[
            CoverageOut(
                outlet=coverage.source.outlet.name if coverage.source.outlet else "",
                framing=coverage.framing,
                source_id=coverage.source_id,
            )
            for coverage in story.coverage
        ],
        sources=[
            SourceOut(
                id=source.id,
                url=source.url,
                title=source.title,
                kind=source.kind,
                outlet=source.outlet.name if source.outlet else None,
                publisher=source.publisher,
                published_on=source.published_on,
            )
            for source in cited.values()
        ],
        corrections=[
            CorrectionOut(
                corrected_at=correction.corrected_at,
                what_was_wrong=correction.what_was_wrong,
                what_changed=correction.what_changed,
            )
            for correction in story.corrections
        ],
    )


@router.get("/corrections", response_model=list[CorrectionEntry])
def list_corrections(session: SessionDep) -> list[CorrectionEntry]:
    """Every correction to a published story, newest first."""
    rows = session.execute(
        select(Correction, Story)
        .join(Story, Correction.story_id == Story.id)
        .where(Story.status == "published")
        .order_by(Correction.corrected_at.desc(), Correction.id.desc())
    ).all()
    return [
        CorrectionEntry(
            corrected_at=correction.corrected_at,
            what_was_wrong=correction.what_was_wrong,
            what_changed=correction.what_changed,
            story_slug=story.slug,
            story_headline=story.headline,
        )
        for correction, story in rows
    ]
