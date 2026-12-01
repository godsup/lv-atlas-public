"""Turning untrusted feed content into plain text, clean addresses and comparable words.

Nothing from a feed is stored as HTML: tags are dropped, the text inside them is kept, and
script, style and similar elements are dropped whole. The site never renders feed content,
and the newsroom (M4) gets it as plain text wrapped as data.
"""

import re
import unicodedata
from html.parser import HTMLParser
from urllib.parse import urlsplit, urlunsplit

_SKIPPED = frozenset({"script", "style", "template", "noscript", "iframe", "object", "svg"})
_BLOCKS = frozenset({"p", "br", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6"})
# Zero-width and bidirectional-control characters can hide text from a human reviewer.
_INVISIBLE = re.compile("[​-‏‪-‮⁠-⁤⁦-⁩﻿]")
_SPACES = re.compile(r"\s+")


class _TextOnly(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _SKIPPED:
            self._skip_depth += 1
        elif tag in _BLOCKS:
            self.parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIPPED and self._skip_depth:
            self._skip_depth -= 1
        elif tag in _BLOCKS:
            self.parts.append(" ")

    def handle_data(self, data: str) -> None:
        if not self._skip_depth:
            self.parts.append(data)


def plain_text(html: str, limit: int) -> str:
    """Visible text of an HTML fragment, on one line, at most `limit` characters."""
    parser = _TextOnly()
    parser.feed(html)
    parser.close()
    text = unicodedata.normalize("NFC", "".join(parser.parts))
    text = _INVISIBLE.sub("", text)
    text = "".join(ch for ch in text if ch.isprintable() or ch.isspace())
    text = _SPACES.sub(" ", text).strip()
    if len(text) > limit:
        text = text[: limit - 1].rstrip() + "…"
    return text


_TRACKING = re.compile(r"^(utm_.*|fbclid|gclid|mc_cid|mc_eid|yclid|_ga|ref|ref_src)$", re.I)


def canonical_url(url: str) -> str | None:
    """The address used to spot duplicates, or None if it isn't a usable web address.

    Lowercases the scheme and host, drops the fragment, tracking parameters and a default port.
    """
    try:
        parts = urlsplit(url.strip())
        port = parts.port
    except ValueError:
        return None
    scheme = parts.scheme.lower()
    if scheme not in ("http", "https") or not parts.hostname:
        return None
    host = parts.hostname.lower()
    if port and (scheme, port) not in (("http", 80), ("https", 443)):
        host = f"{host}:{port}"
    # Keep the query as written, minus tracking parameters: "?rss" stays "?rss".
    query = "&".join(
        part
        for part in parts.query.split("&")
        if part and not _TRACKING.match(part.split("=", 1)[0])
    )
    return urlunsplit((scheme, host, parts.path or "/", query, ""))


# Short function words in Latvian, Russian and English. Words under four letters are dropped
# anyway; these are the longer ones that say nothing about what a headline is about.
_STOPWORD_TEXT = """
kas kurš kura kuri kuras kāpēc tomēr taču tāpēc vairs vēl jau arī būs bija nav tiek
tika var varēs savu savā viņš viņa viņi tagad šodien vakar rīt gada gadā pēc pirms
starp līdz kopš caur bez par pret ziņas video foto tiešraide
это как что где когда чтобы после перед более будет было были есть который
которые также только между через году года сегодня вчера видео фото
about after again also among been before being from have into just more over said says
than that their there these they this were what when where which while will with would
year today news video photos live
"""
_STOPWORDS = frozenset(_STOPWORD_TEXT.split())
_WORD = re.compile(r"[^\W_]+", re.UNICODE)


def stem(word: str) -> str:
    """A crude stem: Latvian and Russian change word endings a lot (Rīga, Rīgā, Rīgas;
    saeima, saeimas), so long words keep their first five letters and short ones lose two."""
    return word[:5] if len(word) >= 6 else word[: max(3, len(word) - 2)]


def headline_words(text: str) -> frozenset[str]:
    """Roughly comparable words: lowercased and stemmed, without stop words or short words."""
    words = set()
    for word in _WORD.findall(unicodedata.normalize("NFC", text).casefold()):
        if word.isdigit():
            if len(word) >= 2:
                words.add(word)
        elif len(word) >= 4 and word not in _STOPWORDS:
            words.add(stem(word))
    return frozenset(words)
