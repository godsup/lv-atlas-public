"""ORM models.

Story text is stored per language in JSONB objects ({"lv": "...", "en": "..."}), so Russian
can be added later without new columns. Quotes are the exception: they stay verbatim in the
language they were said in, with an optional translation alongside.
"""

from datetime import date, datetime
from typing import Any

from geoalchemy2 import Geometry, WKBElement
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    MetaData,
    Numeric,
    String,
    Table,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

# Stable constraint names, so Alembic autogenerate produces predictable migrations.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

# A text in several languages: {"lv": "...", "en": "..."}.
type Localized = dict[str, str]


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class WorkerHeartbeat(Base):
    """When each worker process last checked in. /api/health reads it."""

    __tablename__ = "worker_heartbeat"

    worker_name: Mapped[str] = mapped_column(String(100), primary_key=True)
    seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


def _one_of(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(f"'{value}'" for value in values)})"


class Outlet(Base):
    """A news outlet. `owner` is what the "independent sources" rule compares.

    Ownership is never guessed: outlets from the ingestion registry start with no owner until
    the site's owner verifies one. An outlet without a verified owner can't count as an
    independent second source (enforced when the newsroom checks stories, M4).
    """

    __tablename__ = "outlets"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), unique=True)
    url: Mapped[str] = mapped_column(String(2000))
    owner: Mapped[str | None] = mapped_column(String(200))
    language: Mapped[str] = mapped_column(String(8))
    leaning_note: Mapped[Localized | None] = mapped_column(JSONB)


SOURCE_KINDS = ("article", "primary_document", "statement")


class Source(Base):
    """Something a story relies on: an outlet's article, a primary document or a statement."""

    __tablename__ = "sources"
    __table_args__ = (
        CheckConstraint(_one_of("kind", SOURCE_KINDS), name="kind"),
        CheckConstraint("kind <> 'article' OR outlet_id IS NOT NULL", name="article_outlet"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    url: Mapped[str] = mapped_column(String(2000), unique=True)
    title: Mapped[str] = mapped_column(String(500))
    kind: Mapped[str] = mapped_column(String(20))
    # Who issued a document or statement (articles name their outlet instead).
    publisher: Mapped[str | None] = mapped_column(String(200))
    outlet_id: Mapped[int | None] = mapped_column(ForeignKey("outlets.id"))
    published_on: Mapped[date | None] = mapped_column(Date)

    outlet: Mapped[Outlet | None] = relationship()


claim_sources = Table(
    "claim_sources",
    Base.metadata,
    Column("claim_id", ForeignKey("claims.id", ondelete="CASCADE"), primary_key=True),
    Column("source_id", ForeignKey("sources.id"), primary_key=True),
)

sentence_claims = Table(
    "sentence_claims",
    Base.metadata,
    Column("sentence_id", ForeignKey("core_sentences.id", ondelete="CASCADE"), primary_key=True),
    Column("claim_id", ForeignKey("claims.id", ondelete="CASCADE"), primary_key=True),
)

picture_item_sources = Table(
    "picture_item_sources",
    Base.metadata,
    Column("item_id", ForeignKey("picture_items.id", ondelete="CASCADE"), primary_key=True),
    Column("source_id", ForeignKey("sources.id"), primary_key=True),
)

STORY_STATUSES = ("draft", "published")


class Story(Base):
    __tablename__ = "stories"
    __table_args__ = (
        CheckConstraint(_one_of("status", STORY_STATUSES), name="status"),
        CheckConstraint("status <> 'published' OR published_at IS NOT NULL", name="published_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(120), unique=True)
    beat: Mapped[str] = mapped_column(String(40), server_default="politics")
    status: Mapped[str] = mapped_column(String(20), server_default="draft")
    # Hand-written examples (the M2 seed data): the UI labels them so they can't pass as news.
    is_sample: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    headline: Mapped[Localized] = mapped_column(JSONB)
    place_name: Mapped[Localized] = mapped_column(JSONB)
    # A point or an area, in WGS 84 longitude/latitude.
    location: Mapped[WKBElement] = mapped_column(Geometry(geometry_type="GEOMETRY", srid=4326))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    sentences: Mapped[list[CoreSentence]] = relationship(
        order_by="CoreSentence.position", cascade="all, delete-orphan"
    )
    claims: Mapped[list[Claim]] = relationship(
        order_by="Claim.position", cascade="all, delete-orphan"
    )
    quotes: Mapped[list[Quote]] = relationship(
        order_by="Quote.position", cascade="all, delete-orphan"
    )
    picture: Mapped[list[PictureItem]] = relationship(
        order_by="PictureItem.position", cascade="all, delete-orphan"
    )
    coverage: Mapped[list[Coverage]] = relationship(
        order_by="Coverage.position", cascade="all, delete-orphan"
    )
    corrections: Mapped[list[Correction]] = relationship(
        order_by="Correction.corrected_at", cascade="all, delete-orphan", back_populates="story"
    )


CLAIM_STATUSES = ("confirmed", "claimed")


class Claim(Base):
    __tablename__ = "claims"
    __table_args__ = (
        UniqueConstraint("story_id", "position"),
        CheckConstraint(_one_of("status", CLAIM_STATUSES), name="status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    story_id: Mapped[int] = mapped_column(ForeignKey("stories.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer)
    text: Mapped[Localized] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(20))

    sources: Mapped[list[Source]] = relationship(secondary=claim_sources, order_by=Source.id)


class CoreSentence(Base):
    """One sentence of the neutral core, tied to the claims that back it."""

    __tablename__ = "core_sentences"
    __table_args__ = (UniqueConstraint("story_id", "position"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    story_id: Mapped[int] = mapped_column(ForeignKey("stories.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer)
    text: Mapped[Localized] = mapped_column(JSONB)

    claims: Mapped[list[Claim]] = relationship(secondary=sentence_claims, order_by=Claim.position)


class Quote(Base):
    """Who said what: verbatim, in the original language, always with its source."""

    __tablename__ = "quotes"
    __table_args__ = (UniqueConstraint("story_id", "position"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    story_id: Mapped[int] = mapped_column(ForeignKey("stories.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer)
    speaker: Mapped[str] = mapped_column(String(200))
    speaker_role: Mapped[Localized | None] = mapped_column(JSONB)
    text: Mapped[str] = mapped_column(Text)
    language: Mapped[str] = mapped_column(String(8))
    translation: Mapped[Localized | None] = mapped_column(JSONB)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id"))

    source: Mapped[Source] = relationship()


PICTURE_KINDS = ("criticism", "response", "documents")


class PictureItem(Base):
    """One part of "the full picture": the criticism, the response, or what documents show."""

    __tablename__ = "picture_items"
    __table_args__ = (
        UniqueConstraint("story_id", "position"),
        CheckConstraint(_one_of("kind", PICTURE_KINDS), name="kind"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    story_id: Mapped[int] = mapped_column(ForeignKey("stories.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(20))
    text: Mapped[Localized] = mapped_column(JSONB)

    sources: Mapped[list[Source]] = relationship(secondary=picture_item_sources, order_by=Source.id)


class Coverage(Base):
    """How one outlet covered the story, described in our own words, with a link."""

    __tablename__ = "coverage"
    __table_args__ = (UniqueConstraint("story_id", "position"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    story_id: Mapped[int] = mapped_column(ForeignKey("stories.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id"))
    framing: Mapped[Localized] = mapped_column(JSONB)

    source: Mapped[Source] = relationship()


class Correction(Base):
    """A public correction: shown on the story and on the corrections page."""

    __tablename__ = "corrections"

    id: Mapped[int] = mapped_column(primary_key=True)
    story_id: Mapped[int] = mapped_column(ForeignKey("stories.id", ondelete="CASCADE"))
    corrected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    what_was_wrong: Mapped[Localized] = mapped_column(JSONB)
    what_changed: Mapped[Localized] = mapped_column(JSONB)

    story: Mapped[Story] = relationship(back_populates="corrections")


# --- Ingestion (M3) -----------------------------------------------------------------------
# Private working material: feed items hold other outlets' headlines and summaries. They are
# used to find and check stories and are never served publicly.


class Feed(Base):
    """An RSS/Atom feed in the source registry, with the state of its last fetch."""

    __tablename__ = "feeds"

    id: Mapped[int] = mapped_column(primary_key=True)
    outlet_id: Mapped[int] = mapped_column(ForeignKey("outlets.id"))
    url: Mapped[str] = mapped_column(String(2000), unique=True)
    language: Mapped[str] = mapped_column(String(8))
    enabled: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    # For conditional requests: the server's validators from the last full response.
    etag: Mapped[str | None] = mapped_column(String(500))
    last_modified: Mapped[str | None] = mapped_column(String(100))
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ok_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # ok, not_modified, robots, tdm, http_<code>, error
    last_status: Mapped[str | None] = mapped_column(String(40))
    last_error: Mapped[str | None] = mapped_column(String(500))
    failures: Mapped[int] = mapped_column(Integer, server_default=text("0"))

    outlet: Mapped[Outlet] = relationship()


class ItemCluster(Base):
    """Feed items that look like the same news, grouped before any model sees them.

    The scout (M4) turns clusters into story candidates, so it summarises once per cluster.
    """

    __tablename__ = "item_clusters"

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_item_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    items: Mapped[list[FeedItem]] = relationship(
        back_populates="cluster", order_by="FeedItem.published_at"
    )


class FeedItem(Base):
    """One entry from a feed: headline, link and summary, stored as plain text."""

    __tablename__ = "feed_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    feed_id: Mapped[int] = mapped_column(ForeignKey("feeds.id", ondelete="CASCADE"), index=True)
    outlet_id: Mapped[int] = mapped_column(ForeignKey("outlets.id"), index=True)
    # The article address without tracking parameters or fragment: the duplicate check.
    url: Mapped[str] = mapped_column(String(2000), unique=True)
    guid: Mapped[str | None] = mapped_column(String(2000))
    title: Mapped[str] = mapped_column(String(500))
    summary: Mapped[str] = mapped_column(Text, server_default="")
    language: Mapped[str] = mapped_column(String(8))
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    # The article's site asks AI crawlers to stay away (robots.txt), or reserves text and data
    # mining (TDMRep). The newsroom (M4) must not send such an article's text to a model.
    ai_opt_out: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    tdm_reserved: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    # The proposed place: a Wikidata id from the gazetteer, and why it was chosen.
    place_id: Mapped[str | None] = mapped_column(String(20))
    place_note: Mapped[str | None] = mapped_column(String(200))
    location: Mapped[WKBElement | None] = mapped_column(Geometry(geometry_type="POINT", srid=4326))
    cluster_id: Mapped[int | None] = mapped_column(
        ForeignKey("item_clusters.id", ondelete="SET NULL"), index=True
    )

    feed: Mapped[Feed] = relationship()
    outlet: Mapped[Outlet] = relationship()
    cluster: Mapped[ItemCluster | None] = relationship(back_populates="items")


# --- Newsroom (M4) ------------------------------------------------------------------------

CANDIDATE_STATUSES = (
    "extracting",  # waiting for the extractor (fetch the sources, pull out facts and quotes)
    "writing",  # waiting for the writer
    "checking",  # waiting for the fact-checker and the validators
    "review",  # waiting for a human
    "published",
    "declined",
    "failed",  # an agent step failed for good; the error says why
)
CANDIDATE_ORIGINS = ("scout", "manual")
REVIEW_DECISIONS = ("accept", "decline", "send_back")


class Candidate(Base):
    """A possible story, from the scout or a manual submission, on its way to the review queue.

    The worker advances `status` one step at a time. Each step's agent input and output is in
    agent_runs, and each human decision (with its reason) in reviews.
    """

    __tablename__ = "candidates"
    __table_args__ = (
        CheckConstraint(_one_of("status", CANDIDATE_STATUSES), name="status"),
        CheckConstraint(_one_of("origin", CANDIDATE_ORIGINS), name="origin"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    origin: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), index=True)
    beat: Mapped[str] = mapped_column(String(40), server_default="politics")
    cluster_id: Mapped[int | None] = mapped_column(
        ForeignKey("item_clusters.id", ondelete="SET NULL"), unique=True
    )
    pitch: Mapped[str] = mapped_column(Text, server_default="")
    score: Mapped[int | None] = mapped_column(Integer)
    # Manual submissions: the address and/or pasted text, and why it's interesting.
    submitted_url: Mapped[str | None] = mapped_column(String(2000))
    submitted_text: Mapped[str | None] = mapped_column(Text)
    note: Mapped[str] = mapped_column(Text, server_default="")
    # The extractor's fact sheet, the writer's draft and the latest check results (JSON).
    facts: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    draft: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    checks: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # The admin's pin, overriding the proposal: [longitude, latitude] and a place name.
    pin: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    revisions: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    # Failed tries at the current step; after a few the candidate is marked failed.
    attempts: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    error: Mapped[str | None] = mapped_column(Text)
    story_id: Mapped[int | None] = mapped_column(ForeignKey("stories.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    sources: Mapped[list[SourceText]] = relationship(
        secondary="candidate_sources", order_by="SourceText.id"
    )


SOURCE_TEXT_STATUSES = ("ok", "thin", "robots", "tdm", "http_error", "error")
SOURCE_TEXT_KINDS = ("page", "primary_document", "submitted")


class SourceText(Base):
    """The text of a fetched page (or a pasted text), kept privately for checking stories.

    Quotes must appear verbatim here, and published text must not copy it. Never served
    publicly; deleted with the candidates that use it.
    """

    __tablename__ = "source_texts"
    __table_args__ = (
        CheckConstraint(_one_of("status", SOURCE_TEXT_STATUSES), name="status"),
        CheckConstraint(_one_of("kind", SOURCE_TEXT_KINDS), name="kind"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # Pasted text without an address gets "submitted:<n>", which can't back a published claim.
    url: Mapped[str] = mapped_column(String(2000), unique=True)
    outlet_id: Mapped[int | None] = mapped_column(ForeignKey("outlets.id"))
    title: Mapped[str] = mapped_column(String(500), server_default="")
    status: Mapped[str] = mapped_column(String(20))
    kind: Mapped[str] = mapped_column(String(20), server_default="page")
    # The site shuts out AI crawlers: the text is kept for checking our story against it
    # (quotes, copying), but never sent to a model.
    ai_opt_out: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # Declared last: inside the class body, the name `text` would hide sqlalchemy.text.
    text: Mapped[str] = mapped_column(Text, server_default="")

    outlet: Mapped[Outlet | None] = relationship()


candidate_sources = Table(
    "candidate_sources",
    Base.metadata,
    Column("candidate_id", ForeignKey("candidates.id", ondelete="CASCADE"), primary_key=True),
    Column("source_text_id", ForeignKey("source_texts.id", ondelete="CASCADE"), primary_key=True),
)

AGENT_ROLES = (
    "scout",
    "extractor",
    "writer",
    "factchecker",
    "validators",
    "caricaturist",  # M5
    "art_check",  # M5: is an image an illustration, not a photo?
)


class AgentRun(Base):
    """One agent step: what went in, what came out, the model and what it cost."""

    __tablename__ = "agent_runs"
    __table_args__ = (CheckConstraint(_one_of("role", AGENT_ROLES), name="role"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    candidate_id: Mapped[int | None] = mapped_column(
        ForeignKey("candidates.id", ondelete="CASCADE"), index=True
    )
    caricature_id: Mapped[int | None] = mapped_column(
        ForeignKey("caricatures.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[str] = mapped_column(String(20))
    model: Mapped[str | None] = mapped_column(String(80))
    input: Mapped[dict[str, Any]] = mapped_column(JSONB)
    output: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    input_tokens: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    output_tokens: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    cost_usd: Mapped[float] = mapped_column(
        Numeric(10, 6, asdecimal=False), server_default=text("0")
    )
    error: Mapped[str | None] = mapped_column(Text)
    request_id: Mapped[str | None] = mapped_column(String(100))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Review(Base):
    """A human decision on a candidate. The reason is required, always."""

    __tablename__ = "reviews"
    __table_args__ = (
        CheckConstraint(_one_of("decision", REVIEW_DECISIONS), name="decision"),
        CheckConstraint("length(trim(reason)) > 0", name="reason"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    candidate_id: Mapped[int] = mapped_column(
        ForeignKey("candidates.id", ondelete="CASCADE"), index=True
    )
    decision: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str] = mapped_column(Text)
    reviewer: Mapped[str] = mapped_column(String(100))
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PrimaryDomain(Base):
    """Official sites whose pages count as primary documents (admin-editable allowlist)."""

    __tablename__ = "primary_domains"

    domain: Mapped[str] = mapped_column(String(200), primary_key=True)
    note: Mapped[str] = mapped_column(String(200), server_default="")


class AdminSession(Base):
    """A signed-in admin. Only a hash of the cookie's token is stored."""

    __tablename__ = "admin_sessions"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    username: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


# --- Satire (M5) --------------------------------------------------------------------------


class Party(Base):
    """A political party. Every party should have a cast member; the dashboard shows gaps."""

    __tablename__ = "parties"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), unique=True)
    active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))


class CastMember(Base):
    """A politician's recurring animal character, chosen for political behaviour, not looks.

    The animal is checked against a blocklist in code (app/satire/blocklist.py). A member
    without a behaviour rationale can't be drawn.
    """

    __tablename__ = "cast_members"

    id: Mapped[int] = mapped_column(primary_key=True)
    politician: Mapped[str] = mapped_column(String(200), unique=True)
    party_id: Mapped[int | None] = mapped_column(ForeignKey("parties.id", ondelete="SET NULL"))
    animal: Mapped[str] = mapped_column(String(200))
    # A recognisable feature can be the visual hook, but it is never the punchline.
    visual_hook: Mapped[str] = mapped_column(String(500), server_default="")
    rationale: Mapped[str] = mapped_column(Text, server_default="")
    active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))

    party: Mapped[Party | None] = relationship()


CARICATURE_STATUSES = (
    "requested",  # waiting for the caricature agent to write a brief
    "needs_art",  # the brief is ready; waiting for an uploaded or generated image
    "review",  # waiting for a human
    "published",
    "declined",
    "failed",
)
IMAGE_ORIGINS = ("uploaded", "generated")


class Caricature(Base):
    """One caricature: a real, verified quote, a cast member and a scene, then the art."""

    __tablename__ = "caricatures"
    __table_args__ = (
        CheckConstraint(_one_of("status", CARICATURE_STATUSES), name="status"),
        CheckConstraint(
            f"image_origin IS NULL OR {_one_of('image_origin', IMAGE_ORIGINS)}",
            name="image_origin",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    status: Mapped[str] = mapped_column(String(20), index=True)
    cast_member_id: Mapped[int | None] = mapped_column(
        ForeignKey("cast_members.id", ondelete="SET NULL")
    )
    # The quote, always taken from a published story: never written by an agent.
    quote_id: Mapped[int | None] = mapped_column(ForeignKey("quotes.id", ondelete="SET NULL"))
    # The scene, in English: what the picture shows. The words come only from the quote.
    scene: Mapped[str] = mapped_column(Text, server_default="")
    image_origin: Mapped[str | None] = mapped_column(String(20))
    image_type: Mapped[str | None] = mapped_column(String(40))
    image: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    checks: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    error: Mapped[str | None] = mapped_column(Text)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    cast_member: Mapped[CastMember | None] = relationship()
    quote: Mapped[Quote | None] = relationship()


class CaricatureReview(Base):
    """A human decision on a caricature, with its required reason."""

    __tablename__ = "caricature_reviews"
    __table_args__ = (
        CheckConstraint(_one_of("decision", ("accept", "decline")), name="decision"),
        CheckConstraint("length(trim(reason)) > 0", name="reason"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    caricature_id: Mapped[int] = mapped_column(
        ForeignKey("caricatures.id", ondelete="CASCADE"), index=True
    )
    decision: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str] = mapped_column(Text)
    reviewer: Mapped[str] = mapped_column(String(100))
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# --- Weather (M6) -------------------------------------------------------------------------


class WeatherSnapshot(Base):
    """Wind and waves on a grid, as fetched by the worker. Visitors only ever read these."""

    __tablename__ = "weather_snapshots"

    id: Mapped[int] = mapped_column(primary_key=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    # The time the values are for (the provider's "current" time step).
    valid_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    source: Mapped[str] = mapped_column(String(100))
    data: Mapped[dict[str, Any]] = mapped_column(JSONB)


# --- Military planes and ships --------------------------------------------------------------


class MilitarySnapshot(Base):
    """The latest positions of one kind ("aircraft" or "ships"). One row each, overwritten by
    every refresh, so no movement history builds up."""

    __tablename__ = "military_snapshots"

    kind: Mapped[str] = mapped_column(String(20), primary_key=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    contacts: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
