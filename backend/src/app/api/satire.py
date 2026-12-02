"""Public satire API: published caricatures and their images. Nothing else is ever served."""

from datetime import datetime

from fastapi import APIRouter, HTTPException, Response, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import selectinload, undefer

from app.api.stories import SessionDep
from app.models import Caricature, CastMember, Quote, Story

router = APIRouter(tags=["satire"])

type Localized = dict[str, str]


class CaricatureOut(BaseModel):
    id: int
    published_at: datetime
    image_url: str
    # The image was made by an image model (EU AI Act transparency label).
    ai_generated: bool
    politician: str
    party: str | None
    animal: str
    quote: str
    quote_language: str
    translation: Localized | None
    speaker_role: Localized | None
    source_url: str
    source_title: str
    source_outlet: str | None
    story_slug: str
    story_headline: Localized


@router.get("/caricatures", response_model=list[CaricatureOut])
def list_caricatures(session: SessionDep) -> list[CaricatureOut]:
    rows = session.scalars(
        select(Caricature)
        .where(Caricature.status == "published")
        .options(
            selectinload(Caricature.cast_member).selectinload(CastMember.party),
            selectinload(Caricature.quote).selectinload(Quote.source),
        )
        .order_by(Caricature.published_at.desc())
    ).all()
    out = []
    for caricature in rows:
        quote, member = caricature.quote, caricature.cast_member
        if quote is None or member is None or caricature.published_at is None:
            continue  # its quote or cast member was removed: not shown without them
        story = session.get(Story, quote.story_id)
        if story is None:
            continue
        out.append(
            CaricatureOut(
                id=caricature.id,
                published_at=caricature.published_at,
                image_url=f"/api/caricatures/{caricature.id}/image",
                ai_generated=caricature.image_origin == "generated",
                politician=member.politician,
                party=member.party.name if member.party else None,
                animal=member.animal,
                quote=quote.text,
                quote_language=quote.language,
                translation=quote.translation,
                speaker_role=quote.speaker_role,
                source_url=quote.source.url,
                source_title=quote.source.title,
                source_outlet=quote.source.outlet.name if quote.source.outlet else None,
                story_slug=story.slug,
                story_headline=story.headline,
            )
        )
    return out


def image_response(caricature: Caricature | None) -> Response:
    if caricature is None or caricature.image is None or caricature.image_type is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no image")
    return Response(
        content=caricature.image,
        media_type=caricature.image_type,
        headers={
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'",
            "Cache-Control": "public, max-age=3600",
        },
    )


@router.get("/caricatures/{caricature_id}/image")
def caricature_image(caricature_id: int, session: SessionDep) -> Response:
    caricature = session.scalar(
        select(Caricature)
        .where(Caricature.id == caricature_id, Caricature.status == "published")
        .options(undefer(Caricature.image))
    )
    return image_response(caricature)
