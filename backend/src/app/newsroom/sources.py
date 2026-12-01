"""Fetching the pages a story relies on, and keeping their text privately.

Pages are fetched with the polite fetcher (robots.txt, TDMRep, a pause per site). A page from a
site that shuts out AI crawlers is still fetched, because its text is needed to check our story
against it (quotes, copying), but it's marked so it never reaches a model.

Only public web addresses are fetched: never localhost, private networks or link-local
addresses, whoever supplied the address.
"""

import ipaddress
import socket
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import httpx2 as httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ingest.fetch import Fetcher, FetchError
from app.ingest.text import canonical_url, plain_text
from app.models import FeedItem, Outlet, PrimaryDomain, SourceText

TEXT_LIMIT = 60_000
THIN_BELOW = 400  # characters: a paywall stub, a video page or a teaser
MAX_DOCUMENT_LINKS = 3
MAX_REDIRECTS = 5

_SKIPPED = frozenset({"script", "style", "template", "noscript", "nav", "footer", "aside", "form"})
_KEPT = frozenset({"p", "h1", "h2", "h3", "li", "blockquote"})


class _Article(HTMLParser):
    """Paragraph text, preferring what's inside <article> or <main>, plus title and links."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.links: list[str] = []
        self._in_title = False
        self._skip = 0
        self._container = 0
        self._block: list[str] | None = None
        self.inside: list[str] = []
        self.outside: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _SKIPPED:
            self._skip += 1
        elif tag in ("article", "main"):
            self._container += 1
        elif tag == "title":
            self._in_title = True
        elif tag == "meta":
            values = dict(attrs)
            if values.get("property") == "og:title" and values.get("content"):
                self.title = values["content"] or self.title
        elif tag == "a":
            href = dict(attrs).get("href")
            if href:
                self.links.append(href)
        if tag in _KEPT and not self._skip:
            self._block = []

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIPPED and self._skip:
            self._skip -= 1
        elif tag in ("article", "main") and self._container:
            self._container -= 1
        elif tag == "title":
            self._in_title = False
        if tag in _KEPT and self._block is not None:
            text = " ".join("".join(self._block).split())
            if text:
                (self.inside if self._container else self.outside).append(text)
            self._block = None

    def handle_data(self, data: str) -> None:
        if self._in_title and not self.title:
            self.title = data.strip()
        if self._block is not None and not self._skip:
            self._block.append(data)


def article_text(html: str) -> tuple[str, str, list[str]]:
    """(title, text, links) of a page. Text is plain, paragraphs separated by blank lines."""
    parser = _Article()
    parser.feed(html)
    parser.close()
    blocks = parser.inside or parser.outside
    text = "\n\n".join(plain_text(block, 5000) for block in blocks)
    return plain_text(parser.title, 500), text[:TEXT_LIMIT], parser.links


def is_public_address(url: str) -> bool:
    """True only for http(s) addresses whose host resolves to public IP addresses."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return False
    try:
        infos = socket.getaddrinfo(parts.hostname, parts.port or 443, proto=socket.IPPROTO_TCP)
    except OSError, UnicodeError:
        return False
    for info in infos:
        address = ipaddress.ip_address(info[4][0])
        if not address.is_global or address.is_multicast:
            return False
    return bool(infos)


def is_primary(url: str, domains: set[str]) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return any(host == domain or host.endswith("." + domain) for domain in domains)


def primary_domains(session: Session) -> set[str]:
    return set(session.scalars(select(PrimaryDomain.domain)))


def _outlet_for(session: Session, url: str) -> Outlet | None:
    """The registry outlet an address belongs to: by its feed items, else by host."""
    item_outlet = session.scalar(select(FeedItem.outlet_id).where(FeedItem.url == url).limit(1))
    if item_outlet is not None:
        return session.get(Outlet, item_outlet)
    host = (urlsplit(url).hostname or "").lower().removeprefix("www.")
    for outlet in session.scalars(select(Outlet)):
        outlet_host = (urlsplit(outlet.url).hostname or "").lower().removeprefix("www.")
        if outlet_host and (host == outlet_host or host.endswith("." + outlet_host)):
            return outlet
    return None


def fetch_source(
    session: Session,
    fetcher: Fetcher,
    url: str,
    *,
    check_address: bool = True,
) -> tuple[SourceText, list[str]]:
    """Fetch (or reuse) one page. Returns the stored text and links to primary documents."""
    clean = canonical_url(url)
    if clean is None:
        raise ValueError(f"not a web address: {url!r}")
    domains = primary_domains(session)
    existing = session.scalar(select(SourceText).where(SourceText.url == clean))
    if existing is not None and existing.status in ("ok", "thin"):
        return existing, []

    source = existing or SourceText(url=clean)
    source.kind = "primary_document" if is_primary(clean, domains) else "page"
    outlet = _outlet_for(session, clean)
    source.outlet_id = outlet.id if outlet else None
    session.add(source)
    links: list[str] = []

    # Redirects are followed here, one hop at a time, so every hop is checked: a page must not
    # be able to bounce the fetcher to a private address. The fetcher's client must not follow
    # redirects itself (see newsroom_client()).
    target = clean
    for _hop in range(MAX_REDIRECTS + 1):
        if check_address and not is_public_address(target):
            source.status = "error"
            return source, links
        if not fetcher.allowed(target):
            source.status = "robots"
            return source, links
        if fetcher.tdm_reserved(target):
            source.status = "tdm"
            return source, links
        try:
            response, body = fetcher.get(target)
        except FetchError:
            source.status = "error"
            return source, links
        location = response.headers.get("location")
        if response.status_code in (301, 302, 303, 307, 308) and location:
            next_target = canonical_url(urljoin(target, location))
            if next_target is None:
                break
            target = next_target
            continue
        break
    else:
        source.status = "error"  # too many redirects
        return source, links

    source.ai_opt_out = fetcher.ai_opt_out(target) or fetcher.ai_opt_out(clean)
    if response.status_code != 200:
        source.status = "http_error"
        return source, links
    if fetcher.tdm_reserved(target, response.headers):
        source.status = "tdm"
        return source, links
    if "html" not in response.headers.get("content-type", "html"):
        source.status = "error"  # PDFs and other formats aren't read yet
        return source, links

    title, text, raw_links = article_text(body.decode(response.encoding or "utf-8", "replace"))
    source.title = title[:500]
    source.text = text
    source.status = "ok" if len(text) >= THIN_BELOW else "thin"
    for href in raw_links:
        absolute = canonical_url(urljoin(target, href))
        if absolute and absolute != clean and is_primary(absolute, domains):
            links.append(absolute)
    return source, list(dict.fromkeys(links))[:MAX_DOCUMENT_LINKS]


def newsroom_client(timeout_seconds: float = 20.0) -> httpx.Client:
    """An HTTP client for article pages. It doesn't follow redirects: fetch_source does."""
    return httpx.Client(
        follow_redirects=False,
        timeout=timeout_seconds,
        headers={"Accept": "text/html, application/xhtml+xml;q=0.9, */*;q=0.5"},
    )
