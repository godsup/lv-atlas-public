"""Reading RSS and Atom feeds into plain entries.

feedparser does the format work. Everything it returns is treated as untrusted: titles and
summaries become plain text, links must be ordinary web addresses, and dates in the future
are pulled back to now.
"""

import calendar
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import feedparser

from app.ingest.text import canonical_url, plain_text

TITLE_LIMIT = 500
SUMMARY_LIMIT = 2000
MAX_ENTRIES = 300


@dataclass(frozen=True)
class Entry:
    url: str
    guid: str | None
    title: str
    summary: str
    published_at: datetime


def _date(entry: Any, now: datetime) -> datetime:
    for key in ("published_parsed", "updated_parsed"):
        parsed = entry.get(key)
        if parsed:
            when = datetime.fromtimestamp(calendar.timegm(parsed), UTC)
            return min(when, now)  # a feed can't announce news from the future
    return now


def parse_feed(body: bytes, content_type: str | None, now: datetime) -> list[Entry]:
    parsed = feedparser.parse(
        body,
        response_headers={"content-type": content_type} if content_type else None,
        sanitize_html=True,
        resolve_relative_uris=False,
    )
    entries = []
    oldest_useful = now - timedelta(days=60)
    for raw in parsed.entries[:MAX_ENTRIES]:
        url = canonical_url(str(raw.get("link") or ""))
        title = plain_text(str(raw.get("title") or ""), TITLE_LIMIT)
        if url is None or not title:
            continue
        published = _date(raw, now)
        if published < oldest_useful:
            continue
        guid = raw.get("id")
        entries.append(
            Entry(
                url=url,
                guid=str(guid)[:2000] if guid else None,
                title=title,
                summary=plain_text(str(raw.get("summary") or ""), SUMMARY_LIMIT),
                published_at=published,
            )
        )
    return entries
