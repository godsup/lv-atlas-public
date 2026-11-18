"""Logging setup shared by the API and the worker."""

import logging


def configure_logging(level: str) -> None:
    logging.basicConfig(
        level=level.upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    # APScheduler logs two INFO lines per job run (every 30 s for the heartbeat alone),
    # which would bury the worker's own messages. Warnings and errors still come through.
    logging.getLogger("apscheduler").setLevel(logging.WARNING)
