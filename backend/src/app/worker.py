"""Background worker: a heartbeat, feed ingestion (M3), pruning and the agent newsroom (M4).

Weather (M6) and military positions refresh here too. The scheduler only fires
timers: pipeline state lives in database status columns.

Run with: python -m app.worker
"""

import logging
import signal
import socket
from datetime import UTC, datetime, timedelta
from types import FrameType

import httpx2 as httpx
from apscheduler.schedulers.blocking import BlockingScheduler
from pydantic import SecretStr
from sqlalchemy import Engine, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import create_db_engine
from app.ingest.fetch import Fetcher, make_client
from app.ingest.run import ingest, prune
from app.ingest.signals import BalticWatchSource
from app.log import configure_logging
from app.military.feeds import KEYLESS_AIRCRAFT_SECONDS, Kind
from app.military.feeds import refresh as refresh_military
from app.models import Caricature, WorkerHeartbeat
from app.newsroom.llm import AnthropicLLM, LLMError
from app.newsroom.pipeline import Newsroom, advance, run_scout, spent_today
from app.newsroom.sources import newsroom_client
from app.satire import caricatures
from app.weather.openmeteo import refresh as refresh_weather

log = logging.getLogger(__name__)


def record_heartbeat(engine: Engine, worker_name: str) -> None:
    stmt = insert(WorkerHeartbeat).values(worker_name=worker_name)
    stmt = stmt.on_conflict_do_update(
        index_elements=[WorkerHeartbeat.worker_name],
        set_={"seen_at": func.now()},
    )
    with engine.begin() as conn:
        conn.execute(stmt)
    log.debug("heartbeat recorded for %s", worker_name)


def ingest_job(engine: Engine, fetcher: Fetcher, interval_minutes: int) -> None:
    result = ingest(engine, fetcher, datetime.now(UTC), timedelta(minutes=interval_minutes))
    if result.feeds:
        log.info("ingestion: %d feeds read, %d new items", len(result.feeds), result.new_items)


def prune_job(engine: Engine, keep_days: int) -> None:
    deleted = prune(engine, datetime.now(UTC), keep_days)
    log.info("pruned %d feed items older than %d days", deleted, keep_days)


def newsroom_job(engine: Engine, newsroom: Newsroom) -> None:
    now = datetime.now(UTC)
    created = run_scout(engine, newsroom, now)
    if created:
        log.info("scout: %d new candidates", created)
    steps = advance(engine, newsroom, now)
    if steps:
        log.info("newsroom: %d steps taken", steps)
    satire_step(engine, newsroom, now)


def satire_step(engine: Engine, newsroom: Newsroom, now: datetime) -> None:
    """One caricature brief a week, plus any the editor asked for."""
    with Session(engine) as session, session.begin():
        if not caricatures.week_has_caricature(session, now):
            session.add(Caricature(status="requested", created_at=now, updated_at=now))
    with Session(engine) as session:
        waiting = session.scalars(
            select(Caricature.id).where(Caricature.status == "requested").limit(2)
        ).all()
    for caricature_id in waiting:
        with Session(engine) as session, session.begin():
            caricature = session.get_one(Caricature, caricature_id)
            left = newsroom.settings.llm_daily_budget_usd - spent_today(session, now)
            try:
                caricatures.propose(
                    session,
                    newsroom.llm,
                    newsroom.settings.model_writer,
                    caricature,
                    now,
                    budget_left=left,
                )
            except (LLMError, caricatures.CaricatureError) as error:
                log.info("caricature %s waits: %s", caricature_id, error)
                caricature.error = str(error)[:2000]
            caricature.updated_at = now


def weather_job(engine: Engine, api_key: str | None, user_agent: str) -> None:
    with httpx.Client(timeout=30, headers={"User-Agent": user_agent}) as client:
        if refresh_weather(engine, client, datetime.now(UTC), api_key):
            log.info("weather snapshot stored")


def military_job(engine: Engine, kind: Kind, api_key: str | None, user_agent: str) -> None:
    with httpx.Client(timeout=30, headers={"User-Agent": user_agent}) as client:
        count = refresh_military(engine, client, kind, datetime.now(UTC), api_key)
    if count is not None:
        log.debug("military %s: %d contacts", kind, count)


def build_scheduler(
    settings: Settings,
    engine: Engine,
    fetcher: Fetcher | None = None,
    newsroom: Newsroom | None = None,
) -> BlockingScheduler:
    scheduler = BlockingScheduler(timezone="Europe/Riga")
    scheduler.add_job(
        record_heartbeat,
        "interval",
        seconds=settings.worker_heartbeat_seconds,
        args=[engine, settings.worker_name or socket.gethostname()],
        id="heartbeat",
        next_run_time=datetime.now(UTC),  # beat once immediately on start
        max_instances=1,
        coalesce=True,
    )
    if fetcher is not None and settings.ingest_enabled:
        # Wakes every few minutes; each feed decides whether it is due (and backs off when
        # it keeps failing). Only feeds in the registry are read.
        scheduler.add_job(
            ingest_job,
            "interval",
            minutes=5,
            args=[engine, fetcher, settings.ingest_interval_minutes],
            id="ingest",
            next_run_time=datetime.now(UTC) + timedelta(seconds=15),
            max_instances=1,
            coalesce=True,
        )
        scheduler.add_job(
            prune_job,
            "cron",
            hour=4,
            minute=17,
            args=[engine, settings.ingest_keep_days],
            id="prune",
            max_instances=1,
            coalesce=True,
        )
    if settings.weather_enabled:
        key = settings.open_meteo_api_key
        scheduler.add_job(
            weather_job,
            "interval",
            hours=settings.weather_refresh_hours,
            args=[engine, key.get_secret_value() if key else None, settings.ingest_user_agent],
            id="weather",
            next_run_time=datetime.now(UTC) + timedelta(seconds=30),
            max_instances=1,
            coalesce=True,
        )
    if settings.military_enabled:
        adsb_key = settings.adsb_lol_api_key
        aircraft_seconds = settings.military_aircraft_seconds
        if adsb_key is None:
            aircraft_seconds = max(aircraft_seconds, KEYLESS_AIRCRAFT_SECONDS)
        kinds: tuple[tuple[Kind, int, SecretStr | None], ...] = (
            ("aircraft", aircraft_seconds, adsb_key),
            ("ships", settings.military_ships_seconds, None),
        )
        for kind, seconds, secret in kinds:
            scheduler.add_job(
                military_job,
                "interval",
                seconds=seconds,
                args=[
                    engine,
                    kind,
                    secret.get_secret_value() if secret else None,
                    settings.ingest_user_agent,
                ],
                id=f"military-{kind}",
                next_run_time=datetime.now(UTC) + timedelta(seconds=10),
                max_instances=1,
                coalesce=True,
            )
    if newsroom is not None:
        # Scouts when due (every few hours), then moves a few candidates one step on. Each
        # step stops by itself once today's model budget is spent.
        scheduler.add_job(
            newsroom_job,
            "interval",
            minutes=5,
            args=[engine, newsroom],
            id="newsroom",
            next_run_time=datetime.now(UTC) + timedelta(seconds=60),
            max_instances=1,
            coalesce=True,
        )
    return scheduler


def _exit_on_sigterm(_signum: int, _frame: FrameType | None) -> None:
    raise SystemExit(0)  # `docker stop` sends SIGTERM; exit through the cleanup below


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    engine = create_db_engine(settings)
    client = make_client()
    fetcher = Fetcher(client, settings.ingest_user_agent, settings.ingest_host_delay_seconds)
    page_client = newsroom_client()
    newsroom = None
    if settings.newsroom_enabled and settings.anthropic_api_key is not None:
        newsroom = Newsroom(
            llm=AnthropicLLM(settings.anthropic_api_key.get_secret_value()),
            fetcher=Fetcher(
                page_client, settings.ingest_user_agent, settings.ingest_host_delay_seconds
            ),
            settings=settings,
            signals=[BalticWatchSource(settings.baltic_watch_url)],
        )
    scheduler = build_scheduler(settings, engine, fetcher, newsroom)
    signal.signal(signal.SIGTERM, _exit_on_sigterm)
    log.info(
        "worker started, heartbeat every %ss, ingestion %s, newsroom %s",
        settings.worker_heartbeat_seconds,
        "on" if settings.ingest_enabled else "off",
        "on" if newsroom else "off (no ANTHROPIC_API_KEY or NEWSROOM_ENABLED=false)",
    )
    try:
        scheduler.start()
    except KeyboardInterrupt, SystemExit:
        log.info("worker stopping")
    finally:
        client.close()
        page_client.close()
        engine.dispose()


if __name__ == "__main__":
    main()
