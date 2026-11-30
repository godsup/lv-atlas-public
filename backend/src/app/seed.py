"""Load the hand-written sample stories (M2) into the database.

Run from backend/: `uv run python -m app.seed`. Loading again replaces the samples rather than
duplicating them. Every sample is made up (people, councils, parties and outlets) and flagged
`is_sample`, which the site shows on the pin and the story. It refuses to run in production.
"""

import logging
import sys
from importlib.resources import files

from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import create_db_engine
from app.log import configure_logging
from app.stories.draft import Bundle
from app.stories.store import StoryRuleError, save_bundle

log = logging.getLogger(__name__)


def load_sample_bundle() -> Bundle:
    raw = files("app.sample_data").joinpath("stories.json").read_text(encoding="utf-8")
    return Bundle.model_validate_json(raw)


def main() -> int:
    settings = get_settings()
    configure_logging(settings.log_level)
    if settings.app_env == "production":
        log.error("refusing to load sample stories into a production database")
        return 1

    bundle = load_sample_bundle()
    engine = create_db_engine(settings)
    try:
        with Session(engine) as session, session.begin():
            stories = save_bundle(session, bundle)
            log.info("loaded %d sample stories", len(stories))
    except StoryRuleError as error:
        log.error("%s", error)
        return 1
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    sys.exit(main())
