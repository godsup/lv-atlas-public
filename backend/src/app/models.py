"""ORM models.

Story text is stored per language in JSONB objects ({"lv": "...", "en": "..."}), so Russian
can be added later without new columns. Quotes are the exception: they stay verbatim in the
language they were said in, with an optional translation alongside.
"""

from datetime import date, datetime

from geoalchemy2 import Geometry, WKBElement
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    MetaData,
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
