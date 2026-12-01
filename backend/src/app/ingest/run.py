"""One ingestion pass: read every feed that is due, store new items, place and group them."""

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, cast

from geoalchemy2 import WKTElement
from sqlalchemy import CursorResult, Engine, delete, exists, select
from sqlalchemy.orm import Session

from app.ingest.cluster import WINDOW, Candidate, Words, best_cluster
from app.ingest.feeds import Entry, parse_feed
from app.ingest.fetch import Fetcher, FetchError
from app.ingest.geocode import propose_place
from app.models import Feed, FeedItem, ItemCluster

log = logging.getLogger(__name__)

MAX_BACKOFF_STEPS = 5  # a failing feed is retried after 2, 4 … 32 intervals


@dataclass
class FeedResult:
    url: str
    status: str
    new_items: int = 0


@dataclass
class RunResult:
    feeds: list[FeedResult] = field(default_factory=list)

    @property
    def new_items(self) -> int:
        return sum(feed.new_items for feed in self.feeds)


def is_due(feed: Feed, now: datetime, interval: timedelta) -> bool:
    if feed.checked_at is None:
        return True
    wait = interval * (1 << min(feed.failures, MAX_BACKOFF_STEPS))
    return feed.checked_at + wait <= now


class _Clusters:
    """Recent items' words, so new items can find their cluster without re-reading the DB."""

    def __init__(self, session: Session, now: datetime) -> None:
        self.session = session
        rows = session.execute(
            select(
                FeedItem.cluster_id,
                FeedItem.language,
                FeedItem.published_at,
                FeedItem.title,
                FeedItem.summary,
            ).where(FeedItem.published_at >= now - 2 * WINDOW, FeedItem.cluster_id.is_not(None))
        )
        self.candidates = [
            Candidate(cluster_id, language, published_at, Words.of(title, summary))
            for cluster_id, language, published_at, title, summary in rows
            if cluster_id is not None
        ]

    def assign(self, item: FeedItem) -> None:
        words = Words.of(item.title, item.summary)
        cluster_id = best_cluster(words, item.language, item.published_at, self.candidates)
        if cluster_id is None:
            cluster = ItemCluster(last_item_at=item.published_at)
            self.session.add(cluster)
            self.session.flush()
        else:
            cluster = self.session.get_one(ItemCluster, cluster_id)
            cluster.last_item_at = max(cluster.last_item_at, item.published_at)
        item.cluster_id = cluster.id
        self.candidates.append(Candidate(cluster.id, item.language, item.published_at, words))


def _store_entries(
    session: Session,
    feed: Feed,
    entries: list[Entry],
    fetcher: Fetcher,
    clusters: _Clusters,
    now: datetime,
) -> int:
    urls = {entry.url for entry in entries}
    known = set(session.scalars(select(FeedItem.url).where(FeedItem.url.in_(urls))))
    added = 0
    for entry in entries:
        if entry.url in known:
            continue
        known.add(entry.url)
        item = FeedItem(
            feed_id=feed.id,
            outlet_id=feed.outlet_id,
            url=entry.url,
            guid=entry.guid,
            title=entry.title,
            summary=entry.summary,
            language=feed.language,
            published_at=entry.published_at,
            first_seen_at=now,
            ai_opt_out=fetcher.ai_opt_out(entry.url),
            tdm_reserved=fetcher.tdm_reserved(entry.url),
        )
        proposal = propose_place(entry.title, entry.summary)
        if proposal:
            lon, lat = proposal.place.point
            item.place_id = proposal.place.id
            item.place_note = proposal.note[:200]
            # GeoAlchemy2 accepts WKT on write; the mapped type describes what reads return.
            item.location = WKTElement(f"POINT({lon} {lat})", srid=4326)  # type: ignore[assignment]
        session.add(item)
        session.flush()
        clusters.assign(item)
        added += 1
    return added


def _fail(feed: Feed, status: str, error: str | None = None) -> FeedResult:
    feed.last_status = status
    feed.last_error = error[:500] if error else None
    feed.failures += 1
    return FeedResult(feed.url, status)


def ingest_feed(
    session: Session, feed: Feed, fetcher: Fetcher, clusters: _Clusters, now: datetime
) -> FeedResult:
    feed.checked_at = now
    if not fetcher.allowed(feed.url):
        # Not a failure of the feed: the site said no. Checked again next interval.
        feed.last_status, feed.last_error = "robots", "robots.txt disallows our user agent"
        return FeedResult(feed.url, "robots")

    headers = {}
    if feed.etag:
        headers["If-None-Match"] = feed.etag
    if feed.last_modified:
        headers["If-Modified-Since"] = feed.last_modified
    try:
        response, body = fetcher.get(feed.url, headers)
    except FetchError as error:
        return _fail(feed, "error", str(error))

    if response.status_code == 304:
        feed.last_status, feed.last_error, feed.failures, feed.ok_at = "not_modified", None, 0, now
        return FeedResult(feed.url, "not_modified")
    if response.status_code != 200:
        return _fail(feed, f"http_{response.status_code}")
    if fetcher.tdm_reserved(feed.url, response.headers):
        feed.last_status, feed.last_error = "tdm", "text and data mining reserved (TDMRep)"
        return FeedResult(feed.url, "tdm")

    entries = parse_feed(body, response.headers.get("content-type"), now)
    added = _store_entries(session, feed, entries, fetcher, clusters, now)
    feed.etag = (response.headers.get("etag") or "")[:500] or None
    feed.last_modified = (response.headers.get("last-modified") or "")[:100] or None
    feed.last_status, feed.last_error, feed.failures, feed.ok_at = "ok", None, 0, now
    return FeedResult(feed.url, "ok", added)


def ingest(
    engine: Engine, fetcher: Fetcher, now: datetime, interval: timedelta, *, force: bool = False
) -> RunResult:
    """Read every enabled feed that is due (or all of them with `force`). Each feed is its own
    transaction, so one broken feed doesn't undo the others."""
    result = RunResult()
    with Session(engine) as session:
        feed_ids = session.scalars(select(Feed.id).where(Feed.enabled).order_by(Feed.id)).all()
    for feed_id in feed_ids:
        try:
            with Session(engine) as session, session.begin():
                feed = session.get_one(Feed, feed_id)
                if not force and not is_due(feed, now, interval):
                    continue
                outcome = ingest_feed(session, feed, fetcher, _Clusters(session, now), now)
        except Exception as error:  # a malformed feed must not stop the others
            log.exception("feed %s failed", feed_id)
            with Session(engine) as session, session.begin():
                feed = session.get_one(Feed, feed_id)
                feed.checked_at = now
                outcome = _fail(feed, "error", f"{type(error).__name__}: {error}")
        result.feeds.append(outcome)
        log.info("feed %s: %s, %d new", outcome.url, outcome.status, outcome.new_items)
    return result


def prune(engine: Engine, now: datetime, keep_days: int) -> int:
    """Delete feed items older than `keep_days`, and clusters left empty. Returns items deleted."""
    with Session(engine) as session, session.begin():
        result = session.execute(
            delete(FeedItem).where(FeedItem.first_seen_at < now - timedelta(days=keep_days))
        )
        deleted = cast(CursorResult[Any], result).rowcount
        session.execute(
            delete(ItemCluster).where(~exists().where(FeedItem.cluster_id == ItemCluster.id))
        )
    return deleted or 0
