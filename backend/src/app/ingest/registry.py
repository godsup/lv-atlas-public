"""The source registry: outlets and their feeds, loaded from sources.json into the database."""

from importlib.resources import files

from pydantic import BaseModel, ConfigDict, Field, HttpUrl
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Feed, Outlet


class FeedEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: HttpUrl
    language: str = Field(pattern=r"^[a-z]{2}$")
    enabled: bool = True


class OutletEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    url: HttpUrl
    language: str = Field(pattern=r"^[a-z]{2}$")
    owner: str | None = Field(default=None, max_length=200)
    feeds: list[FeedEntry]


class Registry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    about: str = ""
    outlets: list[OutletEntry]


def load_registry() -> Registry:
    raw = files("app.ingest").joinpath("sources.json").read_text(encoding="utf-8")
    return Registry.model_validate_json(raw)


def sync_registry(session: Session, registry: Registry) -> tuple[int, int]:
    """Add or update outlets and feeds. Returns (outlets, feeds) added.

    Nothing is removed, and an owner already in the database is never overwritten: the owner
    verifies ownership there, not in this file.
    """
    added_outlets = added_feeds = 0
    for entry in registry.outlets:
        outlet = session.scalar(select(Outlet).where(Outlet.name == entry.name))
        if outlet is None:
            outlet = Outlet(name=entry.name, url=str(entry.url), language=entry.language)
            session.add(outlet)
            added_outlets += 1
        outlet.url = str(entry.url)
        outlet.language = entry.language
        if outlet.owner is None and entry.owner:
            outlet.owner = entry.owner
        session.flush()

        for feed_entry in entry.feeds:
            url = str(feed_entry.url)
            feed = session.scalar(select(Feed).where(Feed.url == url))
            if feed is None:
                feed = Feed(url=url, enabled=feed_entry.enabled)
                session.add(feed)
                added_feeds += 1
            feed.outlet_id = outlet.id
            feed.language = feed_entry.language
    session.flush()
    return added_outlets, added_feeds
