"""The hard rules that need the fetched source text (SPEC §5), checked by plain code.

They run after every model step and again when a human accepts a story, next to the structural
rules in app/stories/rules.py. Any problem blocks publishing. No model output can switch them
off: they only look at the assembled story and the texts we fetched ourselves.

1. Quotes appear verbatim in their source (only whitespace and quote characters may differ).
2. `confirmed` claims: wire copy republished by several outlets counts as one source.
3. No copying: no long word-for-word run shared with a source, outside the quotes.
4. "How it was covered" links point to articles we actually fetched (or saw in a feed).
5. Claims, quotes and the full picture rest only on publicly readable text.
"""

import re
import unicodedata
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import FeedItem, SourceText
from app.newsroom.assemble import Assembled
from app.stories.rules import Problem
from app.stories.store import check_bundle

# A run of this many words shared with one source is copying (names and titles are shorter).
COPY_RUN_WORDS = 12
# Two articles sharing this share of their 8-word sequences are one text (wire copy).
WIRE_COPY_SHARE = 0.35
_NGRAM = 8

_QUOTES = str.maketrans(dict.fromkeys("“”„‟«»‹›〝〞＂", '"') | dict.fromkeys("‘’‚‛′", "'"))  # noqa: RUF001
_WORD = re.compile(r"[^\W_]+", re.UNICODE)


def normalize_for_quotes(text: str) -> str:
    """Only whitespace and quote characters are normalised; case and spelling must match."""
    text = unicodedata.normalize("NFC", text).translate(_QUOTES)
    return " ".join(text.split())


def quote_found(quote: str, source_text: str) -> bool:
    needle = normalize_for_quotes(quote).strip(" \"'")
    return bool(needle) and needle in normalize_for_quotes(source_text)


def words(text: str) -> list[str]:
    return _WORD.findall(unicodedata.normalize("NFC", text).casefold())


def longest_shared_run(ours: list[str], theirs: list[str], allowed: set[tuple[str, ...]]) -> int:
    """Length of the longest word run in `ours` that also appears in `theirs`.

    Runs made only of words inside an attributed quote (`allowed` n-grams) don't count.
    """
    if not ours or not theirs:
        return 0
    index: dict[str, list[int]] = {}
    for position, word in enumerate(theirs):
        index.setdefault(word, []).append(position)
    best = 0
    previous: dict[int, int] = {}  # position in theirs -> run length ending there
    for i, word in enumerate(ours):
        current: dict[int, int] = {}
        for j in index.get(word, ()):
            current[j] = previous.get(j - 1, 0) + 1
        previous = current
        for length in current.values():
            if length > best:
                run = tuple(ours[i - length + 1 : i + 1])
                if not _inside_quote(run, allowed):
                    best = length
    return best


def _inside_quote(run: tuple[str, ...], allowed: set[tuple[str, ...]]) -> bool:
    size = min(len(run), _NGRAM)
    return all(run[k : k + size] in allowed for k in range(len(run) - size + 1))


def _ngrams(tokens: list[str], size: int = _NGRAM) -> set[tuple[str, ...]]:
    return {tuple(tokens[i : i + size]) for i in range(len(tokens) - size + 1)}


def same_text(a: str, b: str) -> bool:
    """Whether two articles are (nearly) the same text, e.g. one agency report republished."""
    grams_a, grams_b = _ngrams(words(a)), _ngrams(words(b))
    if not grams_a or not grams_b:
        return False
    return len(grams_a & grams_b) / min(len(grams_a), len(grams_b)) >= WIRE_COPY_SHARE


def _our_texts(assembled: Assembled) -> Iterable[tuple[str, str]]:
    story = assembled.bundle.stories[0]
    for language in ("lv", "en"):
        yield "headline", story.headline.get(language, "")
        for i, sentence in enumerate(story.sentences):
            yield f"sentences[{i}]", sentence.text.get(language, "")
        for i, claim in enumerate(story.claims):
            yield f"claims[{i}]", claim.text.get(language, "")
        for i, item in enumerate(story.picture):
            yield f"picture[{i}]", item.text.get(language, "")
        for i, covered in enumerate(story.coverage):
            yield f"coverage[{i}]", covered.framing.get(language, "")


def check_texts(session: Session, assembled: Assembled) -> list[Problem]:
    problems: list[Problem] = []
    story = assembled.bundle.stories[0]
    texts = assembled.texts
    sources = {source.key: source for source in assembled.bundle.sources}

    def readable(key: str, where: str) -> SourceText | None:
        source = texts.get(key)
        if source is None:
            return None
        if source.status != "ok":
            problems.append(
                Problem("source-not-readable", where, f"{source.url} ({source.status})")
            )
            return None
        return source

    # 1. Quotes, verbatim.
    for i, quote in enumerate(story.quotes):
        source = readable(quote.source, f"quotes[{i}]")
        if source is not None and not quote_found(quote.text, source.text):
            problems.append(
                Problem(
                    "quote-not-verbatim", f"quotes[{i}]", f"{quote.speaker}: not in {source.url}"
                )
            )

    # 5. Claims and the full picture rest on readable text.
    for i, claim in enumerate(story.claims):
        for key in claim.sources:
            readable(key, f"claims[{i}]")
    for i, item in enumerate(story.picture):
        for key in item.sources:
            readable(key, f"picture[{i}]")

    # 2. Wire copy: confirmed by articles only, but they're the same text.
    for i, claim in enumerate(story.claims):
        if claim.status != "confirmed":
            continue
        cited = [sources[key] for key in claim.sources if key in sources]
        if any(source.kind == "primary_document" for source in cited):
            continue
        articles = [texts[s.key] for s in cited if s.kind == "article" and s.key in texts]
        owners = {
            (source.outlet.owner or "").strip().casefold()
            for source in articles
            if source.outlet is not None and source.outlet.owner
        }
        if len(owners) < 2:
            continue  # the structural rule already reports this
        independent = any(
            a.outlet is not None
            and b.outlet is not None
            and a.outlet.owner
            and b.outlet.owner
            and a.outlet.owner.strip().casefold() != b.outlet.owner.strip().casefold()
            and not same_text(a.text, b.text)
            for k, a in enumerate(articles)
            for b in articles[k + 1 :]
        )
        if not independent:
            problems.append(
                Problem(
                    "confirmed-by-one-text",
                    f"claims[{i}]",
                    f"{claim.key}: the articles carry the same text (likely one agency report)",
                )
            )

    # 3. No copying, apart from attributed quotes.
    allowed: set[tuple[str, ...]] = set()
    for quote in story.quotes:
        allowed |= {
            gram for size in range(1, _NGRAM + 1) for gram in _ngrams(words(quote.text), size)
        }
    source_words = {key: words(source.text) for key, source in texts.items() if source.text}
    for where, text in _our_texts(assembled):
        ours = words(text)
        for key, theirs in source_words.items():
            run = longest_shared_run(ours, theirs, allowed)
            if run >= COPY_RUN_WORDS:
                problems.append(
                    Problem("copied-text", where, f"{run} words in a row from {texts[key].url}")
                )
                break

    # 4. Coverage links point to real articles.
    for i, covered in enumerate(story.coverage):
        source = texts.get(covered.source)
        if source is None:
            continue
        seen_in_feed = session.scalar(select(FeedItem.id).where(FeedItem.url == source.url))
        if source.status not in ("ok", "thin") and seen_in_feed is None:
            problems.append(
                Problem("coverage-not-fetched", f"coverage[{i}]", f"{source.url} ({source.status})")
            )
    return problems


def check_all(session: Session, assembled: Assembled) -> list[Problem]:
    """Every rule: assembly problems, the structural rules and the text-based ones."""
    structural = [problem for _slug, problem in check_bundle(assembled.bundle)]
    return [*assembled.problems, *structural, *check_texts(session, assembled)]
