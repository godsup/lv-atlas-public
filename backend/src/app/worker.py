"""Background worker. M0 runs only a heartbeat job.

Later milestones add RSS ingestion (M3), agent runs (M4) and weather refreshes (M6). The
scheduler only fires timers: pipeline state lives in database status columns.

Run with: python -m app.worker
"""

import logging
import signal
import socket
from datetime import UTC, datetime
from types import FrameType

from apscheduler.schedulers.blocking import BlockingScheduler
from sqlalchemy import Engine, func
from sqlalchemy.dialects.postgresql import insert

from app.config import Settings, get_settings
from app.db import create_db_engine
from app.log import configure_logging
from app.models import WorkerHeartbeat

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


def build_scheduler(settings: Settings, engine: Engine) -> BlockingScheduler:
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
    return scheduler


def _exit_on_sigterm(_signum: int, _frame: FrameType | None) -> None:
    raise SystemExit(0)  # `docker stop` sends SIGTERM; exit through the cleanup below


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    engine = create_db_engine(settings)
    scheduler = build_scheduler(settings, engine)
    signal.signal(signal.SIGTERM, _exit_on_sigterm)
    log.info("worker started, heartbeat every %ss", settings.worker_heartbeat_seconds)
    try:
        scheduler.start()
    except KeyboardInterrupt, SystemExit:
        log.info("worker stopping")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
