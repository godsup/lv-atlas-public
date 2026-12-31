"""Military planes and ships. Run from backend/:

uv run python -m app.military fetch     fetch both now (the worker does this itself)
"""

import sys
from datetime import UTC, datetime

import httpx2 as httpx

from app.config import get_settings
from app.db import create_db_engine
from app.log import configure_logging
from app.military.feeds import PROVIDERS, refresh


def main() -> int:
    if sys.argv[1:] != ["fetch"]:
        sys.stderr.write(__doc__ or "")
        return 2
    settings = get_settings()
    configure_logging(settings.log_level)
    engine = create_db_engine(settings)
    key = settings.adsb_lol_api_key.get_secret_value() if settings.adsb_lol_api_key else None
    failed = False
    with httpx.Client(timeout=30, headers={"User-Agent": settings.ingest_user_agent}) as client:
        for kind in PROVIDERS:
            count = refresh(engine, client, kind, datetime.now(UTC), key)
            failed = failed or count is None
            sys.stdout.write(f"{kind}: {'failed' if count is None else count}\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
