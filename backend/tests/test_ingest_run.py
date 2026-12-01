"""Ingestion against the database: registry, a full pass over fake feeds, retries and pruning."""

from datetime import UTC, datetime, timedelta

import httpx2 as httpx
from sqlalchemy import Engine, func, select, text
from sqlalchemy.orm import Session

from app.config import Settings
from app.ingest.fetch import Fetcher
from app.ingest.registry import Registry, load_registry, sync_registry
from app.ingest.run import ingest, is_due, prune
from app.models import Feed, FeedItem, ItemCluster, Outlet
from app.worker import build_scheduler

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
INTERVAL = timedelta(minutes=20)


def rss(*items: tuple[str, str, str]) -> str:
    body = "".join(
        f"<item><title>{title}</title><link>{link}</link><description>{summary}</description>"
        "<pubDate>Tue, 01 Dec 2026 09:00:00 +0000</pubDate></item>"
        for title, link, summary in items
    )
    return (
        f'<?xml version="1.0"?><rss version="2.0"><channel><title>T</title>{body}</channel></rss>'
    )


A_FEED = rss(
    (
        "Saeima pieņēma 2027. gada valsts budžetu",
        "https://a.lv/budzets?utm_source=rss",
        "Deputāti Saeimā nobalsoja par budžetu.",
    ),
    ("Liepājā atklāta jauna skola", "https://a.lv/skola", "Skola Liepājā."),
)
B_FEED = rss(
    (
        "Saeima galīgajā lasījumā pieņem valsts budžetu 2027. gadam",
        "https://b.lv/zinas/budzets",
        "Budžets pieņemts Saeimā.",
    ),
    ("Same article again", "https://a.lv/budzets", "Republished link"),
)


class FakeWeb:
    def __init__(self) -> None:
        self.routes: dict[str, httpx.Response] = {
            "https://a.lv/rss": httpx.Response(200, text=A_FEED, headers={"ETag": '"v1"'}),
            "https://b.lv/rss": httpx.Response(200, text=B_FEED),
            "https://b.lv/robots.txt": httpx.Response(200, text="User-agent: GPTBot\nDisallow: /"),
            "https://blocked.lv/robots.txt": httpx.Response(200, text="User-agent: *\nDisallow: /"),
        }
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.headers.get("If-None-Match") == '"v1"':
            return httpx.Response(304)
        return self.routes.get(str(request.url), httpx.Response(404))


def fetcher_for(web: FakeWeb) -> Fetcher:
    client = httpx.Client(transport=httpx.MockTransport(web))
    return Fetcher(client, "lv-atlas/0.1", 0, sleep=lambda _s: None)


def add_feeds(db: Engine, *urls: str) -> None:
    with Session(db) as session, session.begin():
        for name in ("A", "B"):
            session.add(Outlet(name=name, url=f"https://{name.lower()}.lv/", language="lv"))
        session.flush()
        outlets = {o.name: o.id for o in session.scalars(select(Outlet))}
        for url in urls:
            outlet = "B" if "b.lv" in url else "A"
            session.add(Feed(url=url, language="lv", outlet_id=outlets[outlet]))


def test_registry_loads_and_never_overwrites_an_owner(db: Engine) -> None:
    registry = load_registry()
    with Session(db) as session, session.begin():
        assert sync_registry(session, registry) == (
            len(registry.outlets),
            sum(len(outlet.feeds) for outlet in registry.outlets),
        )
        session.scalars(select(Outlet).where(Outlet.name == "LSM")).one().owner = "Verified owner"
    with Session(db) as session, session.begin():
        assert sync_registry(session, registry) == (0, 0)  # loading again adds nothing
        lsm = session.scalars(select(Outlet).where(Outlet.name == "LSM")).one()
        assert lsm.owner == "Verified owner"
        assert session.scalar(
            select(func.count()).select_from(Outlet).where(Outlet.owner.is_(None))
        )
        lrt = session.scalars(select(Feed).where(Feed.url.like("%lrt.lt%"))).one()
        assert lrt.url == "https://www.lrt.lt/en/news-in-english?rss"


def test_registry_owner_comes_from_the_file_only_when_empty(db: Engine) -> None:
    registry = Registry.model_validate(
        {
            "outlets": [
                {
                    "name": "X",
                    "url": "https://x.lv/",
                    "language": "lv",
                    "owner": "X Group",
                    "feeds": [{"url": "https://x.lv/rss", "language": "lv"}],
                }
            ]
        }
    )
    with Session(db) as session, session.begin():
        sync_registry(session, registry)
        assert session.scalars(select(Outlet)).one().owner == "X Group"


def test_ingest_stores_new_items_once_and_groups_the_same_news(db: Engine) -> None:
    add_feeds(db, "https://a.lv/rss", "https://b.lv/rss")
    web = FakeWeb()

    result = ingest(db, fetcher_for(web), NOW, INTERVAL)

    assert [(feed.status, feed.new_items) for feed in result.feeds] == [("ok", 2), ("ok", 1)]
    with Session(db) as session:
        items = {item.url: item for item in session.scalars(select(FeedItem))}
        assert set(items) == {
            "https://a.lv/budzets",
            "https://a.lv/skola",
            "https://b.lv/zinas/budzets",
        }
        budget_a, budget_b = items["https://a.lv/budzets"], items["https://b.lv/zinas/budzets"]
        school = items["https://a.lv/skola"]
        # Two outlets' budget reports share a cluster; the school story has its own.
        assert budget_a.cluster_id == budget_b.cluster_id != school.cluster_id
        assert session.scalar(select(func.count()).select_from(ItemCluster)) == 2
        # Places: the school is in Liepāja; the budget is national, so Riga with a reason.
        assert school.place_id == "Q167668"
        assert budget_a.place_id == "Q1773"
        assert budget_a.place_note
        coords = session.execute(
            text("SELECT ST_X(location), ST_Y(location) FROM feed_items WHERE url = :u"),
            {"u": "https://a.lv/skola"},
        ).one()
        assert round(coords[0], 1) == 21.0
        assert round(coords[1], 1) == 56.5
        # b.lv shuts out AI crawlers: its items are marked, a.lv's are not.
        assert budget_b.ai_opt_out
        assert not budget_a.ai_opt_out
        feed_a = session.scalars(select(Feed).where(Feed.url == "https://a.lv/rss")).one()
        assert feed_a.etag == '"v1"'
        assert feed_a.last_status == "ok"


def test_feeds_are_read_again_only_when_due_and_unchanged_feeds_cost_nothing(db: Engine) -> None:
    add_feeds(db, "https://a.lv/rss")
    web = FakeWeb()
    fetcher = fetcher_for(web)
    ingest(db, fetcher, NOW, INTERVAL)

    assert ingest(db, fetcher, NOW + timedelta(minutes=5), INTERVAL).feeds == []
    later = ingest(db, fetcher, NOW + INTERVAL, INTERVAL)

    assert [feed.status for feed in later.feeds] == ["not_modified"]
    assert web.requests[-1].headers["If-None-Match"] == '"v1"'


def test_robots_disallow_means_the_feed_is_not_requested(db: Engine) -> None:
    add_feeds(db, "https://blocked.lv/rss")
    web = FakeWeb()

    result = ingest(db, fetcher_for(web), NOW, INTERVAL)

    assert [feed.status for feed in result.feeds] == ["robots"]
    assert "https://blocked.lv/rss" not in [str(r.url) for r in web.requests]


def test_failing_feeds_back_off_and_dont_stop_the_others(db: Engine) -> None:
    add_feeds(db, "https://a.lv/missing", "https://a.lv/garbage", "https://b.lv/rss")
    web = FakeWeb()
    web.routes["https://a.lv/garbage"] = httpx.Response(200, content=b"\x00\x01 not xml")

    result = ingest(db, fetcher_for(web), NOW, INTERVAL)

    assert [feed.status for feed in result.feeds] == ["http_404", "ok", "ok"]
    with Session(db) as session:
        missing = session.scalars(select(Feed).where(Feed.url.like("%missing"))).one()
        assert missing.failures == 1
        assert not is_due(missing, NOW + INTERVAL, INTERVAL)  # waits two intervals now
        assert is_due(missing, NOW + 2 * INTERVAL, INTERVAL)


def test_prune_deletes_old_items_and_empty_clusters(db: Engine) -> None:
    add_feeds(db, "https://a.lv/rss")
    ingest(db, fetcher_for(FakeWeb()), NOW, INTERVAL)

    assert prune(db, NOW + timedelta(days=29), keep_days=30) == 0
    assert prune(db, NOW + timedelta(days=31), keep_days=30) == 2
    with Session(db) as session:
        assert session.scalar(select(func.count()).select_from(ItemCluster)) == 0


def test_worker_schedules_ingestion_only_when_enabled(settings: Settings, db: Engine) -> None:
    fetcher = fetcher_for(FakeWeb())
    on = build_scheduler(settings, db, fetcher)
    off = build_scheduler(settings.model_copy(update={"ingest_enabled": False}), db, fetcher)

    assert on.get_job("ingest") is not None
    assert on.get_job("prune") is not None
    assert off.get_job("ingest") is None
