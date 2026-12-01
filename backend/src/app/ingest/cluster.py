"""Grouping feed items that report the same news, without a model.

Two items are compared by their headline and summary words (see `text.headline_words`). An
item joins the cluster of the most similar recent item in the same language if the two are
similar enough, and starts a new cluster otherwise.

It errs towards keeping items apart: a missed merge costs the scout (M4) a second look, while
a wrong merge could mix two stories' sources. Items in different languages are never merged
here, because their words can't be compared. The scout can merge across languages.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

from app.ingest.text import headline_words

WINDOW = timedelta(hours=48)
THRESHOLD = 0.45
MIN_SHARED_HEADLINE_WORDS = 2


@dataclass(frozen=True)
class Words:
    headline: frozenset[str]
    summary: frozenset[str]

    @classmethod
    def of(cls, title: str, summary: str) -> Words:
        headline = headline_words(title)
        # The first sentences carry the news; later ones drift into background.
        lead = " ".join(summary.split()[:40])
        return cls(headline, headline_words(lead) | headline)


@dataclass(frozen=True)
class Candidate:
    cluster_id: int
    language: str
    published_at: datetime
    words: Words


def _dice(a: frozenset[str], b: frozenset[str]) -> float:
    if not a or not b:
        return 0.0
    return 2 * len(a & b) / (len(a) + len(b))


def similarity(a: Words, b: Words) -> float:
    if len(a.headline & b.headline) < MIN_SHARED_HEADLINE_WORDS:
        return 0.0
    return 0.6 * _dice(a.headline, b.headline) + 0.4 * _dice(a.summary, b.summary)


def best_cluster(
    words: Words, language: str, published_at: datetime, candidates: Iterable[Candidate]
) -> int | None:
    best: tuple[float, int] | None = None
    for candidate in candidates:
        if candidate.language != language:
            continue
        if abs(candidate.published_at - published_at) > WINDOW:
            continue
        score = similarity(words, candidate.words)
        if score >= THRESHOLD and (best is None or score > best[0]):
            best = (score, candidate.cluster_id)
    return best[1] if best else None
