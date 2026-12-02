"""Admin API for satire: parties, the cast registry and the caricature queue.

Same sign-in and header rules as the rest of /api/admin (app/api/admin.py).
"""

from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Body, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload, undefer

from app.api.admin import AdminDep, RunOut
from app.api.satire import image_response
from app.api.stories import SessionDep
from app.config import Settings
from app.models import (
    AgentRun,
    Caricature,
    CaricatureReview,
    CastMember,
    Party,
    Quote,
)
from app.newsroom.assemble import problems_json
from app.newsroom.llm import AnthropicLLM
from app.satire import caricatures as satire
from app.satire.blocklist import blocked_animals

router = APIRouter(prefix="/admin", tags=["admin-satire"])

type Localized = dict[str, str]


def _now() -> datetime:
    return datetime.now(UTC)


# --- Parties and the cast ---------------------------------------------------------------------


class PartyIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    active: bool = True


class PartyOut(PartyIn):
    id: int
    cast_members: int
    caricatures: int


@router.get("/parties", response_model=list[PartyOut])
def list_parties(_user: AdminDep, session: SessionDep) -> list[PartyOut]:
    members = dict(
        session.execute(
            select(CastMember.party_id, func.count()).group_by(CastMember.party_id)
        ).all()
    )
    drawn = dict(
        session.execute(
            select(CastMember.party_id, func.count())
            .join(Caricature, Caricature.cast_member_id == CastMember.id)
            .where(Caricature.status == "published")
            .group_by(CastMember.party_id)
        ).all()
    )
    return [
        PartyOut(
            id=p.id,
            name=p.name,
            active=p.active,
            cast_members=members.get(p.id, 0),
            caricatures=drawn.get(p.id, 0),
        )
        for p in session.scalars(select(Party).order_by(Party.name))
    ]


@router.post("/parties", status_code=status.HTTP_201_CREATED)
def add_party(body: PartyIn, _user: AdminDep, session: SessionDep) -> None:
    session.add(Party(name=body.name.strip(), active=body.active))
    try:
        session.commit()
    except IntegrityError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, "that party exists") from error


@router.patch("/parties/{party_id}", status_code=status.HTTP_204_NO_CONTENT)
def update_party(party_id: int, body: PartyIn, _user: AdminDep, session: SessionDep) -> None:
    party = session.get(Party, party_id)
    if party is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such party")
    party.name, party.active = body.name.strip(), body.active
    session.commit()


class CastIn(BaseModel):
    politician: str = Field(min_length=1, max_length=200)
    party_id: int | None = None
    animal: str = Field(min_length=1, max_length=200)
    visual_hook: str = Field(default="", max_length=500)
    rationale: str = Field(default="", max_length=4000)
    active: bool = True


class CastOut(CastIn):
    id: int
    party: str | None
    problems: list[dict[str, str]]
    caricatures: int


def _refuse_blocked(body: CastIn) -> None:
    groups = blocked_animals(body.animal) + blocked_animals(body.visual_hook)
    if groups:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            {"message": "blocked animal", "groups": sorted(set(groups))},
        )


@router.get("/cast", response_model=list[CastOut])
def list_cast(_user: AdminDep, session: SessionDep) -> list[CastOut]:
    drawn = dict(
        session.execute(
            select(Caricature.cast_member_id, func.count())
            .where(Caricature.status == "published")
            .group_by(Caricature.cast_member_id)
        ).all()
    )
    members = session.scalars(
        select(CastMember).options(selectinload(CastMember.party)).order_by(CastMember.politician)
    ).all()
    return [
        CastOut(
            id=m.id,
            politician=m.politician,
            party_id=m.party_id,
            party=m.party.name if m.party else None,
            animal=m.animal,
            visual_hook=m.visual_hook,
            rationale=m.rationale,
            active=m.active,
            problems=problems_json(satire.cast_problems(m)),
            caricatures=drawn.get(m.id, 0),
        )
        for m in members
    ]


def _save_cast(member: CastMember, body: CastIn, session: Session) -> None:
    if body.party_id is not None and session.get(Party, body.party_id) is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "no such party")
    member.politician = " ".join(body.politician.split())
    member.party_id = body.party_id
    member.animal = body.animal.strip()
    member.visual_hook = body.visual_hook.strip()
    member.rationale = body.rationale.strip()
    member.active = body.active
    session.add(member)  # only now, so a half-filled member is never flushed
    try:
        session.commit()
    except IntegrityError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, "that politician is in the cast") from error


@router.post("/cast", status_code=status.HTTP_201_CREATED)
def add_cast(body: CastIn, _user: AdminDep, session: SessionDep) -> None:
    _refuse_blocked(body)
    _save_cast(CastMember(), body, session)


@router.put("/cast/{member_id}", status_code=status.HTTP_204_NO_CONTENT)
def update_cast(member_id: int, body: CastIn, _user: AdminDep, session: SessionDep) -> None:
    _refuse_blocked(body)
    member = session.get(CastMember, member_id)
    if member is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such cast member")
    _save_cast(member, body, session)


# --- Caricatures ------------------------------------------------------------------------------


class QuoteChoice(BaseModel):
    id: int
    speaker: str
    text: str
    language: str
    cast_member_id: int
    animal: str


@router.get("/caricature-quotes", response_model=list[QuoteChoice])
def caricature_quotes(_user: AdminDep, session: SessionDep) -> list[QuoteChoice]:
    """Verified quotes from the last two weeks whose speaker is in the cast."""
    return [
        QuoteChoice(
            id=option.quote.id,
            speaker=option.quote.speaker,
            text=option.quote.text,
            language=option.quote.language,
            cast_member_id=option.member.id,
            animal=option.member.animal,
        )
        for option in satire.eligible_quotes(session, _now())
    ]


class CaricatureSummary(BaseModel):
    id: int
    status: str
    politician: str | None
    quote: str | None
    has_image: bool
    error: str | None
    updated_at: datetime


class CaricatureReviewOut(BaseModel):
    decision: str
    reason: str
    reviewer: str
    decided_at: datetime


class CaricatureDetail(CaricatureSummary):
    scene: str
    image_origin: str | None
    image_prompt: str | None
    quote_language: str | None
    source_url: str | None
    animal: str | None
    checks: dict[str, Any] | None
    problems: list[dict[str, str]]
    runs: list[RunOut]
    reviews: list[CaricatureReviewOut]


def _summary(c: Caricature) -> CaricatureSummary:
    return CaricatureSummary(
        id=c.id,
        status=c.status,
        politician=c.cast_member.politician if c.cast_member else None,
        quote=c.quote.text if c.quote else None,
        has_image=c.image_type is not None,
        error=c.error,
        updated_at=c.updated_at,
    )


@router.get("/caricatures", response_model=list[CaricatureSummary])
def list_caricatures(_user: AdminDep, session: SessionDep) -> list[CaricatureSummary]:
    rows = session.scalars(
        select(Caricature).order_by(Caricature.updated_at.desc()).limit(200)
    ).all()
    return [_summary(c) for c in rows]


def _get(session: Session, caricature_id: int) -> Caricature:
    caricature = session.get(Caricature, caricature_id)
    if caricature is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such caricature")
    return caricature


def _detail(session: Session, c: Caricature) -> CaricatureDetail:
    runs = session.scalars(
        select(AgentRun).where(AgentRun.caricature_id == c.id).order_by(AgentRun.id)
    ).all()
    reviews = session.scalars(
        select(CaricatureReview)
        .where(CaricatureReview.caricature_id == c.id)
        .order_by(CaricatureReview.id)
    ).all()
    return CaricatureDetail(
        **_summary(c).model_dump(),
        scene=c.scene,
        image_origin=c.image_origin,
        image_prompt=satire.image_prompt(c) if c.scene else None,
        quote_language=c.quote.language if c.quote else None,
        source_url=c.quote.source.url if c.quote else None,
        animal=c.cast_member.animal if c.cast_member else None,
        checks=c.checks,
        problems=problems_json(satire.check_caricature(session, c))
        if c.status not in ("requested", "failed")
        else [],
        runs=[
            RunOut(
                id=r.id,
                role=r.role,
                model=r.model,
                input=r.input,
                output=r.output,
                input_tokens=r.input_tokens,
                output_tokens=r.output_tokens,
                cost_usd=float(r.cost_usd),
                error=r.error,
                started_at=r.started_at,
            )
            for r in runs
        ],
        reviews=[
            CaricatureReviewOut(
                decision=r.decision, reason=r.reason, reviewer=r.reviewer, decided_at=r.decided_at
            )
            for r in reviews
        ],
    )


@router.get("/caricatures/{caricature_id}", response_model=CaricatureDetail)
def get_caricature(caricature_id: int, _user: AdminDep, session: SessionDep) -> CaricatureDetail:
    return _detail(session, _get(session, caricature_id))


class CreateIn(BaseModel):
    quote_id: int
    cast_member_id: int
    scene: str = Field(min_length=1, max_length=4000)


@router.post("/caricatures", response_model=CaricatureDetail, status_code=status.HTTP_201_CREATED)
def create_caricature(body: CreateIn, _user: AdminDep, session: SessionDep) -> CaricatureDetail:
    if (
        session.get(Quote, body.quote_id) is None
        or session.get(CastMember, body.cast_member_id) is None
    ):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "unknown quote or cast member")
    caricature = satire.create(
        session,
        quote_id=body.quote_id,
        cast_member_id=body.cast_member_id,
        scene=body.scene,
        now=_now(),
    )
    session.commit()
    return _detail(session, caricature)


@router.post(
    "/caricatures/request", response_model=CaricatureDetail, status_code=status.HTTP_201_CREATED
)
def request_caricature(_user: AdminDep, session: SessionDep) -> CaricatureDetail:
    """Ask the caricature agent for a brief; the worker picks it up."""
    now = _now()
    caricature = Caricature(status="requested", created_at=now, updated_at=now)
    session.add(caricature)
    session.commit()
    return _detail(session, caricature)


class SceneIn(BaseModel):
    scene: str = Field(min_length=1, max_length=4000)


@router.put("/caricatures/{caricature_id}/scene", response_model=CaricatureDetail)
def edit_scene(
    caricature_id: int, body: SceneIn, _user: AdminDep, session: SessionDep
) -> CaricatureDetail:
    caricature = _get(session, caricature_id)
    if caricature.status not in ("needs_art", "review"):
        raise HTTPException(status.HTTP_409_CONFLICT, "the scene can't change now")
    caricature.scene = body.scene.strip()
    caricature.updated_at = _now()
    session.commit()
    return _detail(session, caricature)


@router.put("/caricatures/{caricature_id}/image", response_model=CaricatureDetail)
def upload_image(
    caricature_id: int,
    data: Annotated[bytes, Body(media_type="application/octet-stream")],
    request: Request,
    _user: AdminDep,
    session: SessionDep,
) -> CaricatureDetail:
    """The finished art, sent as the raw request body (PNG, JPEG or WebP, up to 5 MB)."""
    caricature = _get(session, caricature_id)
    settings: Settings = request.app.state.settings
    llm = (
        AnthropicLLM(settings.anthropic_api_key.get_secret_value())
        if settings.anthropic_api_key is not None and settings.newsroom_enabled
        else None
    )
    try:
        satire.attach_image(
            session,
            caricature,
            data,
            origin="uploaded",
            now=_now(),
            llm=llm,
            check_model=settings.model_scout,
        )
    except satire.CaricatureError as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from error
    session.commit()
    return _detail(session, caricature)


@router.get("/caricatures/{caricature_id}/image")
def admin_image(caricature_id: int, _user: AdminDep, session: SessionDep) -> Response:
    caricature = session.scalar(
        select(Caricature).where(Caricature.id == caricature_id).options(undefer(Caricature.image))
    )
    response = image_response(caricature)
    response.headers["Cache-Control"] = "no-store"
    return response


class DecisionIn(BaseModel):
    decision: Literal["accept", "decline"]
    reason: str = Field(min_length=1, max_length=4000)


@router.post("/caricatures/{caricature_id}/decision", response_model=CaricatureDetail)
def decide_caricature(
    caricature_id: int, body: DecisionIn, user: AdminDep, session: SessionDep
) -> CaricatureDetail:
    caricature = _get(session, caricature_id)
    try:
        satire.decide(
            session,
            caricature,
            decision=body.decision,
            reason=body.reason,
            reviewer=user,
            now=_now(),
        )
    except satire.ChecksFailedError as error:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"message": "checks failed", "problems": problems_json(error.problems)},
        ) from error
    except satire.CaricatureError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from error
    session.commit()
    return _detail(session, caricature)
