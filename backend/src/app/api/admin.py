"""Admin API: sign-in, the review queue, submissions, sources, corrections and the dashboard.

Every route except login needs a signed-in admin, and every request must carry the
`X-Requested-With` header (see app/auth.py). Nothing here publishes on its own: a story is
published only by an admin's "accept", after every check has passed again.
"""

from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field, HttpUrl
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.stories import (
    ClaimOut,
    CoverageOut,
    PictureOut,
    QuoteOut,
    SentenceOut,
    SessionDep,
    SourceOut,
    StoryDetail,
)
from app.auth import (
    COOKIE_NAME,
    CSRF_HEADER,
    LoginLimiter,
    end_session,
    session_user,
    start_session,
    verify_password,
)
from app.config import Settings
from app.ingest.geocode import gazetteer
from app.models import (
    AgentRun,
    Candidate,
    Correction,
    Feed,
    FeedItem,
    Outlet,
    PrimaryDomain,
    Review,
    Story,
)
from app.newsroom.assemble import Assembled, assemble, problems_json
from app.newsroom.pipeline import ChecksFailedError, decide, spent_today, submit
from app.newsroom.validators import check_all
from app.stories.draft import Bundle

router = APIRouter(prefix="/admin", tags=["admin"])
limiter = LoginLimiter()

type Localized = dict[str, str]


def _now() -> datetime:
    return datetime.now(UTC)


def _settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def require_csrf_header(request: Request) -> None:
    if request.headers.get(CSRF_HEADER) != "lv-atlas":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "missing request header")


def require_admin(request: Request, session: SessionDep) -> str:
    require_csrf_header(request)
    user = session_user(session, request.cookies.get(COOKIE_NAME), _now())
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "sign in first")
    return user


AdminDep = Annotated[str, Depends(require_admin)]


# --- Sign-in ----------------------------------------------------------------------------------


class LoginIn(BaseModel):
    username: str = Field(max_length=100)
    password: str = Field(max_length=500)


class Me(BaseModel):
    username: str


@router.post("/login", response_model=Me)
def login(body: LoginIn, request: Request, response: Response, session: SessionDep) -> Me:
    require_csrf_header(request)
    settings = _settings(request)
    client = request.client.host if request.client else "unknown"
    if limiter.blocked(client):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "too many attempts, wait a while")
    stored = settings.admin_password_hash
    ok = (
        stored is not None
        and body.username == settings.admin_username
        and verify_password(body.password, stored.get_secret_value())
    )
    if not ok:
        limiter.failed(client)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "wrong username or password")
    limiter.succeeded(client)
    token = start_session(session, body.username, _now(), settings.admin_session_hours)
    session.commit()
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=settings.admin_session_hours * 3600,
        httponly=True,
        secure=settings.admin_cookie_secure,
        samesite="strict",
        path="/api/admin",
    )
    return Me(username=body.username)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, response: Response, session: SessionDep) -> None:
    require_csrf_header(request)
    end_session(session, request.cookies.get(COOKIE_NAME))
    session.commit()
    response.delete_cookie(COOKIE_NAME, path="/api/admin")


@router.get("/me", response_model=Me)
def me(user: AdminDep) -> Me:
    return Me(username=user)


# --- Review queue -----------------------------------------------------------------------------


class CandidateSummary(BaseModel):
    id: int
    origin: str
    status: str
    pitch: str
    score: int | None
    headline: Localized | None
    problems: int
    error: str | None
    cost_usd: float
    created_at: datetime
    updated_at: datetime


class RunOut(BaseModel):
    id: int
    role: str
    model: str | None
    input: dict[str, Any]
    output: dict[str, Any] | None
    input_tokens: int
    output_tokens: int
    cost_usd: float
    error: str | None
    started_at: datetime


class ReviewOut(BaseModel):
    decision: str
    reason: str
    reviewer: str
    decided_at: datetime


class SourceTextOut(BaseModel):
    id: int
    url: str
    title: str
    status: str
    kind: str
    ai_opt_out: bool
    outlet: str | None
    characters: int


class CandidateDetail(CandidateSummary):
    note: str
    submitted_url: str | None
    facts: dict[str, Any] | None
    checks: dict[str, Any] | None
    pin: dict[str, Any] | None
    story_slug: str | None
    sources: list[SourceTextOut]
    preview: StoryDetail | None
    problems_now: list[dict[str, str]]
    runs: list[RunOut]
    reviews: list[ReviewOut]


def _costs(session: Session, ids: list[int]) -> dict[int, float]:
    rows = session.execute(
        select(AgentRun.candidate_id, func.sum(AgentRun.cost_usd))
        .where(AgentRun.candidate_id.in_(ids))
        .group_by(AgentRun.candidate_id)
    ).all()
    return {candidate_id: float(cost or 0) for candidate_id, cost in rows if candidate_id}


def _summary(candidate: Candidate, cost: float) -> CandidateSummary:
    headline = (candidate.draft or {}).get("headline")
    return CandidateSummary(
        id=candidate.id,
        origin=candidate.origin,
        status=candidate.status,
        pitch=candidate.pitch,
        score=candidate.score,
        headline=headline,
        problems=len((candidate.checks or {}).get("problems", [])),
        error=candidate.error,
        cost_usd=round(cost, 4),
        created_at=candidate.created_at,
        updated_at=candidate.updated_at,
    )


@router.get("/candidates", response_model=list[CandidateSummary])
def list_candidates(
    _user: AdminDep, session: SessionDep, state: str | None = None
) -> list[CandidateSummary]:
    query = select(Candidate).order_by(Candidate.updated_at.desc()).limit(200)
    if state:
        query = query.where(Candidate.status == state)
    candidates = session.scalars(query).all()
    costs = _costs(session, [c.id for c in candidates])
    return [_summary(c, costs.get(c.id, 0.0)) for c in candidates]


def preview_detail(assembled: Assembled) -> StoryDetail:
    """The draft as the public story panel would show it."""
    bundle: Bundle = assembled.bundle
    story = bundle.stories[0]
    outlets = {outlet.key: outlet.name for outlet in bundle.outlets}
    source_ids = {source.key: int(source.key[1:]) for source in bundle.sources}
    claim_ids = {claim.key: i + 1 for i, claim in enumerate(story.claims)}
    claim_status = {claim.key: claim.status for claim in story.claims}
    now = story.published_at or _now()
    return StoryDetail(
        slug=story.slug,
        headline=story.headline,
        place_name=story.place_name,
        pin=story.location.coordinates,
        area=None,
        published_at=now,
        updated_at=story.updated_at or now,
        is_sample=False,
        corrected=False,
        sentences=[
            SentenceOut(
                text=s.text,
                claim_ids=[claim_ids[k] for k in s.claims if k in claim_ids],
                status="confirmed"
                if s.claims and all(claim_status.get(k) == "confirmed" for k in s.claims)
                else "claimed",
            )
            for s in story.sentences
        ],
        claims=[
            ClaimOut(
                id=claim_ids[c.key],
                text=c.text,
                status=c.status,
                source_ids=[source_ids[k] for k in c.sources if k in source_ids],
            )
            for c in story.claims
        ],
        quotes=[
            QuoteOut(
                speaker=q.speaker,
                speaker_role=q.speaker_role,
                text=q.text,
                language=q.language,
                translation=q.translation,
                source_id=source_ids.get(q.source, 0),
            )
            for q in story.quotes
        ],
        picture=[
            PictureOut(
                kind=p.kind,
                text=p.text,
                source_ids=[source_ids[k] for k in p.sources if k in source_ids],
            )
            for p in story.picture
        ],
        coverage=[
            CoverageOut(
                outlet=outlets.get(
                    next((s.outlet for s in bundle.sources if s.key == c.source), "") or "", ""
                ),
                framing=c.framing,
                source_id=source_ids.get(c.source, 0),
            )
            for c in story.coverage
        ],
        sources=[
            SourceOut(
                id=source_ids[s.key],
                url=str(s.url),
                title=s.title,
                kind=s.kind,
                outlet=outlets.get(s.outlet) if s.outlet else None,
                publisher=s.publisher,
                published_on=s.published_on,
            )
            for s in bundle.sources
        ],
        corrections=[],
    )


def _get_candidate(session: Session, candidate_id: int) -> Candidate:
    candidate = session.get(Candidate, candidate_id)
    if candidate is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such candidate")
    return candidate


def _detail(session: Session, candidate: Candidate) -> CandidateDetail:
    preview = None
    problems_now: list[dict[str, str]] = []
    if candidate.facts is not None and candidate.draft is not None:
        assembled = assemble(session, candidate, _now())
        preview = preview_detail(assembled)
        problems_now = problems_json(check_all(session, assembled))
    runs = session.scalars(
        select(AgentRun).where(AgentRun.candidate_id == candidate.id).order_by(AgentRun.id)
    ).all()
    reviews = session.scalars(
        select(Review).where(Review.candidate_id == candidate.id).order_by(Review.id)
    ).all()
    story_slug = None
    if candidate.story_id:
        story = session.get(Story, candidate.story_id)
        story_slug = story.slug if story else None
    base = _summary(candidate, sum(float(run.cost_usd) for run in runs))
    return CandidateDetail(
        **base.model_dump(),
        note=candidate.note,
        submitted_url=candidate.submitted_url,
        facts=candidate.facts,
        checks=candidate.checks,
        pin=candidate.pin,
        story_slug=story_slug,
        sources=[
            SourceTextOut(
                id=s.id,
                url=s.url,
                title=s.title,
                status=s.status,
                kind=s.kind,
                ai_opt_out=s.ai_opt_out,
                outlet=s.outlet.name if s.outlet else None,
                characters=len(s.text),
            )
            for s in candidate.sources
        ],
        preview=preview,
        problems_now=problems_now,
        runs=[
            RunOut(
                id=run.id,
                role=run.role,
                model=run.model,
                input=run.input,
                output=run.output,
                input_tokens=run.input_tokens,
                output_tokens=run.output_tokens,
                cost_usd=float(run.cost_usd),
                error=run.error,
                started_at=run.started_at,
            )
            for run in runs
        ],
        reviews=[
            ReviewOut(
                decision=r.decision, reason=r.reason, reviewer=r.reviewer, decided_at=r.decided_at
            )
            for r in reviews
        ],
    )


@router.get("/candidates/{candidate_id}", response_model=CandidateDetail)
def get_candidate(candidate_id: int, _user: AdminDep, session: SessionDep) -> CandidateDetail:
    return _detail(session, _get_candidate(session, candidate_id))


class DecisionIn(BaseModel):
    decision: Literal["accept", "decline", "send_back"]
    reason: str = Field(min_length=1, max_length=4000)


@router.post("/candidates/{candidate_id}/decision", response_model=CandidateDetail)
def decide_candidate(
    candidate_id: int, body: DecisionIn, user: AdminDep, session: SessionDep
) -> CandidateDetail:
    candidate = _get_candidate(session, candidate_id)
    try:
        decide(
            session,
            candidate,
            decision=body.decision,
            reason=body.reason,
            reviewer=user,
            now=_now(),
        )
    except ChecksFailedError as error:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"message": "checks failed", "problems": problems_json(error.problems)},
        ) from error
    except ValueError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from error
    session.commit()
    return _detail(session, candidate)


class PinIn(BaseModel):
    place_id: str | None = None
    lon: float | None = Field(default=None, ge=-180, le=180)
    lat: float | None = Field(default=None, ge=-90, le=90)
    name: Localized | None = None


@router.post("/candidates/{candidate_id}/pin", response_model=CandidateDetail)
def set_pin(
    candidate_id: int, body: PinIn, _user: AdminDep, session: SessionDep
) -> CandidateDetail:
    candidate = _get_candidate(session, candidate_id)
    if body.place_id:
        place = next((p for p, _ in gazetteer() if p.id == body.place_id), None)
        if place is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "unknown place")
        lon, lat = place.point
        name = {"lv": place.name["lv"], "en": place.name.get("en", place.name["lv"])}
    elif body.lon is not None and body.lat is not None and body.name and body.name.get("lv"):
        lon, lat, name = (
            body.lon,
            body.lat,
            {"lv": body.name["lv"], "en": body.name.get("en") or body.name["lv"]},
        )
    else:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "give a place, or coordinates and a name"
        )
    candidate.pin = {"lon": lon, "lat": lat, "name": name}
    candidate.updated_at = _now()
    session.commit()
    return _detail(session, candidate)


class PlaceOut(BaseModel):
    id: str
    kind: str
    name: Localized
    point: tuple[float, float]


@router.get("/places", response_model=list[PlaceOut])
def places(_user: AdminDep) -> list[PlaceOut]:
    return [
        PlaceOut(id=p.id, kind=p.kind, name=p.name, point=p.point)
        for p, _ in sorted(gazetteer(), key=lambda entry: entry[0].name["lv"])
    ]


class SubmissionIn(BaseModel):
    url: HttpUrl | None = None
    text: str | None = Field(default=None, max_length=60_000)
    note: str = Field(min_length=1, max_length=4000)


@router.post("/submissions", response_model=CandidateDetail, status_code=status.HTTP_201_CREATED)
def submit_story(body: SubmissionIn, _user: AdminDep, session: SessionDep) -> CandidateDetail:
    text = (body.text or "").strip() or None
    if body.url is None and text is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "give an address or a text")
    candidate = submit(
        session,
        url=str(body.url) if body.url else None,
        text=text,
        note=body.note.strip(),
        now=_now(),
    )
    session.commit()
    return _detail(session, candidate)


# --- Sources ----------------------------------------------------------------------------------


class FeedOut(BaseModel):
    id: int
    url: str
    language: str
    enabled: bool
    last_status: str | None
    ok_at: datetime | None
    items: int


class OutletOut(BaseModel):
    id: int
    name: str
    url: str
    owner: str | None
    language: str
    leaning_note: Localized | None
    feeds: list[FeedOut]


@router.get("/outlets", response_model=list[OutletOut])
def list_outlets(_user: AdminDep, session: SessionDep) -> list[OutletOut]:
    counts = dict(
        session.execute(select(FeedItem.feed_id, func.count()).group_by(FeedItem.feed_id)).all()
    )
    outlets = session.scalars(select(Outlet).order_by(Outlet.name)).all()
    feeds = session.scalars(select(Feed).order_by(Feed.url)).all()
    return [
        OutletOut(
            id=o.id,
            name=o.name,
            url=o.url,
            owner=o.owner,
            language=o.language,
            leaning_note=o.leaning_note,
            feeds=[
                FeedOut(
                    id=f.id,
                    url=f.url,
                    language=f.language,
                    enabled=f.enabled,
                    last_status=f.last_status,
                    ok_at=f.ok_at,
                    items=counts.get(f.id, 0),
                )
                for f in feeds
                if f.outlet_id == o.id
            ],
        )
        for o in outlets
    ]


class OutletPatch(BaseModel):
    owner: str | None = Field(default=None, max_length=200)
    leaning_note: Localized | None = None


@router.patch("/outlets/{outlet_id}", status_code=status.HTTP_204_NO_CONTENT)
def update_outlet(outlet_id: int, body: OutletPatch, _user: AdminDep, session: SessionDep) -> None:
    outlet = session.get(Outlet, outlet_id)
    if outlet is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such outlet")
    fields = body.model_fields_set
    if "owner" in fields:
        outlet.owner = (body.owner or "").strip() or None
    if "leaning_note" in fields:
        outlet.leaning_note = body.leaning_note
    session.commit()


class FeedPatch(BaseModel):
    enabled: bool


@router.patch("/feeds/{feed_id}", status_code=status.HTTP_204_NO_CONTENT)
def update_feed(feed_id: int, body: FeedPatch, _user: AdminDep, session: SessionDep) -> None:
    feed = session.get(Feed, feed_id)
    if feed is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such feed")
    feed.enabled = body.enabled
    session.commit()


DOMAIN_PATTERN = r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$"


class DomainIn(BaseModel):
    domain: str = Field(pattern=DOMAIN_PATTERN)
    note: str = Field(default="", max_length=200)


@router.get("/primary-domains", response_model=list[DomainIn])
def list_domains(_user: AdminDep, session: SessionDep) -> list[DomainIn]:
    rows = session.scalars(select(PrimaryDomain).order_by(PrimaryDomain.domain)).all()
    return [DomainIn(domain=row.domain, note=row.note) for row in rows]


@router.post("/primary-domains", status_code=status.HTTP_204_NO_CONTENT)
def add_domain(body: DomainIn, _user: AdminDep, session: SessionDep) -> None:
    session.merge(PrimaryDomain(domain=body.domain, note=body.note))
    session.commit()


@router.delete("/primary-domains/{domain}", status_code=status.HTTP_204_NO_CONTENT)
def remove_domain(domain: str, _user: AdminDep, session: SessionDep) -> None:
    row = session.get(PrimaryDomain, domain)
    if row is not None:
        session.delete(row)
        session.commit()


# --- Corrections ------------------------------------------------------------------------------


class PublishedOut(BaseModel):
    slug: str
    headline: Localized
    published_at: datetime | None
    corrections: int


@router.get("/stories", response_model=list[PublishedOut])
def published_stories(_user: AdminDep, session: SessionDep) -> list[PublishedOut]:
    stories = session.scalars(
        select(Story).where(Story.status == "published").order_by(Story.published_at.desc())
    ).all()
    return [
        PublishedOut(
            slug=s.slug,
            headline=s.headline,
            published_at=s.published_at,
            corrections=len(s.corrections),
        )
        for s in stories
    ]


class CorrectionIn(BaseModel):
    what_was_wrong: Localized
    what_changed: Localized


@router.post("/stories/{slug}/corrections", status_code=status.HTTP_201_CREATED)
def add_correction(slug: str, body: CorrectionIn, _user: AdminDep, session: SessionDep) -> None:
    story = session.scalar(select(Story).where(Story.slug == slug, Story.status == "published"))
    if story is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such published story")
    for field in (body.what_was_wrong, body.what_changed):
        if not field.get("lv", "").strip() or not field.get("en", "").strip():
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "write it in Latvian and English"
            )
    now = _now()
    story.corrections.append(
        Correction(
            corrected_at=now,
            what_was_wrong={k: body.what_was_wrong[k].strip() for k in ("lv", "en")},
            what_changed={k: body.what_changed[k].strip() for k in ("lv", "en")},
        )
    )
    story.updated_at = now
    session.commit()


# --- Dashboard --------------------------------------------------------------------------------


class WeekOut(BaseModel):
    week: str
    published: int


class DeclineOut(BaseModel):
    candidate_id: int
    reason: str
    decided_at: datetime


class Dashboard(BaseModel):
    spent_today_usd: float
    budget_usd: float
    newsroom_on: bool
    pipeline: dict[str, int]
    weeks: list[WeekOut]
    accepted: int
    declined: int
    accept_rate: float | None
    cost_per_published_usd: float | None
    total_cost_usd: float
    recent_declines: list[DeclineOut]


@router.get("/dashboard", response_model=Dashboard)
def dashboard(request: Request, _user: AdminDep, session: SessionDep) -> Dashboard:
    settings = _settings(request)
    now = _now()
    pipeline = dict(
        session.execute(select(Candidate.status, func.count()).group_by(Candidate.status)).all()
    )
    since = now - timedelta(weeks=8)
    published = session.scalars(
        select(Story.published_at).where(
            Story.status == "published", Story.is_sample.is_(False), Story.published_at >= since
        )
    ).all()
    weeks: dict[str, int] = {}
    for offset in range(7, -1, -1):
        year, week, _ = (now - timedelta(weeks=offset)).isocalendar()
        weeks[f"{year}-W{week:02d}"] = 0
    for when in published:
        if when is not None:
            year, week, _ = when.isocalendar()
            key = f"{year}-W{week:02d}"
            if key in weeks:
                weeks[key] += 1

    decisions = dict(
        session.execute(
            select(Review.decision, func.count(func.distinct(Review.candidate_id))).group_by(
                Review.decision
            )
        ).all()
    )
    accepted, declined = decisions.get("accept", 0), decisions.get("decline", 0)
    total_cost = float(session.scalar(select(func.coalesce(func.sum(AgentRun.cost_usd), 0))) or 0)
    published_cost = session.scalar(
        select(func.coalesce(func.sum(AgentRun.cost_usd), 0))
        .join(Candidate, AgentRun.candidate_id == Candidate.id)
        .where(Candidate.status == "published")
    )
    declines = session.scalars(
        select(Review).where(Review.decision == "decline").order_by(Review.id.desc()).limit(20)
    ).all()
    return Dashboard(
        spent_today_usd=round(spent_today(session, now), 4),
        budget_usd=settings.llm_daily_budget_usd,
        newsroom_on=settings.newsroom_enabled and settings.anthropic_api_key is not None,
        pipeline=pipeline,
        weeks=[WeekOut(week=k, published=v) for k, v in weeks.items()],
        accepted=accepted,
        declined=declined,
        accept_rate=round(accepted / (accepted + declined), 3) if accepted + declined else None,
        cost_per_published_usd=round(float(published_cost or 0) / accepted, 4)
        if accepted
        else None,
        total_cost_usd=round(total_cost, 4),
        recent_declines=[
            DeclineOut(candidate_id=r.candidate_id, reason=r.reason, decided_at=r.decided_at)
            for r in declines
        ],
    )
