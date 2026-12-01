"""Ingestion commands. Run from backend/:

    uv run python -m app.ingest sources      load sources.json into the registry
    uv run python -m app.ingest run          read every enabled feed now
    uv run python -m app.ingest status       each feed's last result
    uv run python -m app.ingest clusters     recent clusters, biggest first

The worker reads due feeds on its own; `run` is for trying things out.
"""

import argparse
import sys
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import create_db_engine
from app.ingest.fetch import Fetcher, make_client
from app.ingest.geocode import place_by_id
from app.ingest.registry import load_registry, sync_registry
from app.ingest.run import ingest
from app.log import configure_logging
from app.models import Feed, FeedItem, Outlet


def _out(line: str = "") -> None:
    sys.stdout.write(line + "\n")


def cmd_sources(settings: Settings) -> int:
    engine = create_db_engine(settings)
    with Session(engine) as session, session.begin():
        outlets, feeds = sync_registry(session, load_registry())
    _out(f"registry loaded: {outlets} outlets and {feeds} feeds added")
    return 0


def cmd_run(settings: Settings) -> int:
    engine = create_db_engine(settings)
    with make_client() as client:
        fetcher = Fetcher(client, settings.ingest_user_agent, settings.ingest_host_delay_seconds)
        result = ingest(
            engine,
            fetcher,
            datetime.now(UTC),
            timedelta(minutes=settings.ingest_interval_minutes),
            force=True,
        )
    for feed in result.feeds:
        _out(f"{feed.status:<13} {feed.new_items:>4} new  {feed.url}")
    _out(f"{result.new_items} new items from {len(result.feeds)} feeds")
    return 0


def cmd_status(settings: Settings) -> int:
    engine = create_db_engine(settings)
    with Session(engine) as session:
        counts = dict(
            session.execute(select(FeedItem.feed_id, func.count()).group_by(FeedItem.feed_id)).all()
        )
        for feed, outlet in session.execute(
            select(Feed, Outlet.name).join(Outlet).order_by(Outlet.name, Feed.url)
        ):
            ok = feed.ok_at.strftime("%Y-%m-%d %H:%M") if feed.ok_at else "never"
            state = feed.last_status or "not read"
            _out(
                f"{outlet:<12} {state:<13} {counts.get(feed.id, 0):>5} items  last ok {ok}  "
                f"{feed.url}{'' if feed.enabled else '  (disabled)'}"
            )
    return 0


def cmd_clusters(settings: Settings, hours: int, min_outlets: int) -> int:
    engine = create_db_engine(settings)
    since = datetime.now(UTC) - timedelta(hours=hours)
    with Session(engine) as session:
        rows = session.execute(
            select(FeedItem.cluster_id, func.count(func.distinct(FeedItem.outlet_id)).label("n"))
            .where(FeedItem.published_at >= since, FeedItem.cluster_id.is_not(None))
            .group_by(FeedItem.cluster_id)
            .having(func.count(func.distinct(FeedItem.outlet_id)) >= min_outlets)
            .order_by(func.count().desc())
            .limit(40)
        ).all()
        for cluster_id, outlets in rows:
            items = session.execute(
                select(FeedItem, Outlet.name)
                .join(Outlet)
                .where(FeedItem.cluster_id == cluster_id)
                .order_by(FeedItem.published_at)
            ).all()
            places = {item.place_id for item, _ in items if item.place_id}
            names = [p.name["lv"] for pid in places if (p := place_by_id(pid))]
            where = ", ".join(names) or "-"
            _out(f"cluster {cluster_id}: {len(items)} items, {outlets} outlets, {where}")
            for item, outlet in items:
                flags = " [AI opt-out]" if item.ai_opt_out else ""
                _out(f"    {outlet:<12} {item.language} {item.title}{flags}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.ingest")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("sources", help="load sources.json into the registry")
    commands.add_parser("run", help="read every enabled feed now")
    commands.add_parser("status", help="show each feed's last result")
    clusters = commands.add_parser("clusters", help="show recent clusters")
    clusters.add_argument("--hours", type=int, default=24)
    clusters.add_argument("--min-outlets", type=int, default=2)
    args = parser.parse_args(argv)

    settings = get_settings()
    configure_logging(settings.log_level)
    match args.command:
        case "sources":
            return cmd_sources(settings)
        case "run":
            return cmd_run(settings)
        case "status":
            return cmd_status(settings)
        case _:
            return cmd_clusters(settings, args.hours, args.min_outlets)


if __name__ == "__main__":
    sys.exit(main())
