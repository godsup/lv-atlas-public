from sqlalchemy import Engine, text

from app.config import Settings
from app.worker import build_scheduler, record_heartbeat


def test_record_heartbeat_keeps_one_row_per_worker(db: Engine) -> None:
    record_heartbeat(db, "worker-a")
    record_heartbeat(db, "worker-a")
    record_heartbeat(db, "worker-b")

    with db.connect() as conn:
        names = (
            conn.execute(text("SELECT worker_name FROM worker_heartbeat ORDER BY worker_name"))
            .scalars()
            .all()
        )

    assert names == ["worker-a", "worker-b"]


def test_scheduler_runs_heartbeat_at_configured_interval(settings: Settings, db: Engine) -> None:
    scheduler = build_scheduler(settings, db)

    job = scheduler.get_job("heartbeat")

    assert job is not None
    assert job.trigger.interval.total_seconds() == settings.worker_heartbeat_seconds
