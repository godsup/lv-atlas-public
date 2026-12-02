"""Weather commands. Run from backend/:

uv run python -m app.weather fetch     fetch wind and waves now (the worker does this itself)
"""

import sys
from datetime import UTC, datetime

import httpx2 as httpx

from app.config import get_settings
from app.db import create_db_engine
from app.log import configure_logging
from app.weather.openmeteo import refresh


def main() -> int:
    if sys.argv[1:] != ["fetch"]:
        sys.stderr.write(__doc__ or "")
        return 2
    settings = get_settings()
    configure_logging(settings.log_level)
    key = settings.open_meteo_api_key.get_secret_value() if settings.open_meteo_api_key else None
    with httpx.Client(timeout=30, headers={"User-Agent": settings.ingest_user_agent}) as client:
        ok = refresh(create_db_engine(settings), client, datetime.now(UTC), key)
    sys.stdout.write("weather snapshot stored\n" if ok else "weather refresh failed\n")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
