"""A polite HTTP fetcher: robots.txt, TDM reservations, a pause per host and a size cap.

- **robots.txt** (RFC 9309) is read once per host and cached. A missing file (4xx) allows
  everything; a server error or no answer disallows everything until the next try.
- **AI opt-outs:** if robots.txt shuts out the well-known AI crawlers for an address, the
  address is marked so the newsroom (M4) won't send its text to a model. The site is still
  read under its rules for our own user agent (headline and link only).
- **TDMRep** (W3C community report): a `tdm-reservation: 1` header, or a matching rule in
  `/.well-known/tdmrep.json`, reserves text and data mining. Reserved feeds aren't read.
"""

import json
import logging
import re
import time
import urllib.robotparser
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import httpx2 as httpx

log = logging.getLogger(__name__)

# Crawlers that sites block when they don't want their text used by AI systems.
AI_AGENTS = ("GPTBot", "ClaudeBot", "anthropic-ai", "CCBot", "Google-Extended")
MAX_BYTES = 5_000_000
HOST_RULES_TTL_SECONDS = 6 * 3600
_MAX_TDM_RULES = 1000
_DISALLOW_ALL = ["User-agent: *", "Disallow: /"]


type Fetched = tuple[httpx.Response, bytes]
FEED_ACCEPT = "application/rss+xml, application/atom+xml, application/xml;q=0.9, */*;q=0.5"


class FetchError(Exception):
    """The response couldn't be used (too big, or the connection failed)."""


@dataclass
class TdmRule:
    pattern: re.Pattern[str]
    reserved: bool


@dataclass
class HostRules:
    robots: urllib.robotparser.RobotFileParser
    tdm: list[TdmRule] = field(default_factory=list)
    loaded_at: float = 0.0


def _origin(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}".lower()


def _path(url: str) -> str:
    parts = urlsplit(url)
    return (parts.path or "/") + (f"?{parts.query}" if parts.query else "")


def tdm_pattern(location: str) -> re.Pattern[str]:
    """A TDMRep location ("/news/*", "/a$") as a regular expression over path and query."""
    anchored = location.endswith("$")
    body = location.removesuffix("$")
    regex = ".*".join(re.escape(part) for part in body.split("*"))
    return re.compile(regex + ("$" if anchored else ""))


def parse_tdmrep(raw: str) -> list[TdmRule]:
    """Rules from a tdmrep.json body. Anything malformed is ignored rather than trusted."""
    try:
        data = json.loads(raw)
    except ValueError:
        return []
    if not isinstance(data, list):
        return []
    rules = []
    for entry in data[:_MAX_TDM_RULES]:
        if not isinstance(entry, dict):
            continue
        location = entry.get("location")
        reservation = entry.get("tdm-reservation")
        if isinstance(location, str) and location.startswith("/") and reservation in (0, 1):
            rules.append(TdmRule(tdm_pattern(location), reservation == 1))
    return rules


class Fetcher:
    def __init__(
        self,
        client: httpx.Client,
        user_agent: str,
        host_delay_seconds: float,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.client = client
        self.user_agent = user_agent
        self.host_delay = host_delay_seconds
        self._clock = clock
        self._sleep = sleep
        self._hosts: dict[str, HostRules] = {}
        self._last_request: dict[str, float] = {}

    # --- Requests ------------------------------------------------------------------------

    def _wait_for_host(self, origin: str) -> None:
        last = self._last_request.get(origin)
        if last is not None:
            wait = self.host_delay - (self._clock() - last)
            if wait > 0:
                self._sleep(wait)
        self._last_request[origin] = self._clock()

    def _get(
        self, url: str, headers: Mapping[str, str] | None = None
    ) -> tuple[httpx.Response, bytes]:
        self._wait_for_host(_origin(url))
        try:
            with self.client.stream(
                "GET", url, headers={"User-Agent": self.user_agent, **(headers or {})}
            ) as response:
                body = bytearray()
                for chunk in response.iter_bytes():
                    body.extend(chunk)
                    if len(body) > MAX_BYTES:
                        raise FetchError(f"response larger than {MAX_BYTES} bytes")
                return response, bytes(body)
        except httpx.HTTPError as error:
            raise FetchError(f"{type(error).__name__}: {error}") from error

    # --- Per-host rules ------------------------------------------------------------------

    def host_rules(self, url: str) -> HostRules:
        origin = _origin(url)
        cached = self._hosts.get(origin)
        if cached and self._clock() - cached.loaded_at < HOST_RULES_TTL_SECONDS:
            return cached

        robots = urllib.robotparser.RobotFileParser()
        try:
            response, body = self._get(f"{origin}/robots.txt")
            if response.status_code < 300:
                robots.parse(body.decode("utf-8", errors="replace").splitlines())
            elif response.status_code < 500:
                robots.parse([])  # no robots.txt: everything is allowed
            else:
                robots.parse(_DISALLOW_ALL)
        except FetchError as error:
            log.warning("robots.txt for %s unreachable, treating as disallowed: %s", origin, error)
            robots.parse(_DISALLOW_ALL)

        tdm: list[TdmRule] = []
        try:
            response, body = self._get(f"{origin}/.well-known/tdmrep.json")
            if response.status_code == 200:
                tdm = parse_tdmrep(body.decode("utf-8", errors="replace"))
        except FetchError:
            pass  # no TDMRep file reachable: no reservation from this source

        rules = HostRules(robots=robots, tdm=tdm, loaded_at=self._clock())
        self._hosts[origin] = rules
        return rules

    def allowed(self, url: str) -> bool:
        return self.host_rules(url).robots.can_fetch(self.user_agent, url)

    def ai_opt_out(self, url: str) -> bool:
        robots = self.host_rules(url).robots
        return any(not robots.can_fetch(agent, url) for agent in AI_AGENTS)

    def tdm_reserved(self, url: str, headers: Mapping[str, str] | None = None) -> bool:
        if headers is not None and headers.get("tdm-reservation", "").strip() == "1":
            return True
        path = _path(url)
        for rule in self.host_rules(url).tdm:
            if rule.pattern.match(path):
                return rule.reserved
        return False

    def get(
        self, url: str, headers: Mapping[str, str] | None = None
    ) -> tuple[httpx.Response, bytes]:
        """GET a page the caller has already checked with `allowed`."""
        return self._get(url, headers)


def make_client(timeout_seconds: float = 20.0) -> httpx.Client:
    return httpx.Client(
        follow_redirects=True,
        max_redirects=5,
        timeout=timeout_seconds,
        headers={
            "Accept": "application/rss+xml, application/atom+xml, application/xml;q=0.9, */*;q=0.5"
        },
    )
