"""Admin sign-in: password hashing, sessions and a login rate limit.

- **Passwords** are hashed with scrypt (standard library). Only the hash is configured
  (`ADMIN_PASSWORD_HASH` in .env), made with `python -m app.admin password`.
- **Sessions** are random tokens in an HttpOnly, SameSite=Strict cookie. The database keeps only
  a SHA-256 of each token, so a database leak doesn't hand out sessions.
- **Requests that change something** must also carry an `X-Requested-With` header, which a
  plain cross-site form can't send (a second guard against cross-site request forgery).
- **Login attempts** are limited per client address and overall.
"""

import base64
import hashlib
import hmac
import secrets
import threading
import time
from collections import deque
from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import AdminSession

COOKIE_NAME = "lv_atlas_admin"
CSRF_HEADER = "X-Requested-With"
_SCRYPT = {"n": 2**15, "r": 8, "p": 1}
_MAXMEM = 64 * 1024 * 1024


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, maxmem=_MAXMEM, dklen=32, **_SCRYPT)
    parts = [
        "scrypt",
        str(_SCRYPT["n"]),
        str(_SCRYPT["r"]),
        str(_SCRYPT["p"]),
        base64.b64encode(salt).decode(),
        base64.b64encode(digest).decode(),
    ]
    return ":".join(parts)


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt, digest = stored.split(":")
        if scheme != "scrypt":
            return False
        expected = base64.b64decode(digest)
        actual = hashlib.scrypt(
            password.encode(),
            salt=base64.b64decode(salt),
            n=int(n),
            r=int(r),
            p=int(p),
            maxmem=_MAXMEM,
            dklen=len(expected),
        )
    except ValueError:
        return False
    return hmac.compare_digest(actual, expected)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def start_session(session: Session, username: str, now: datetime, hours: int) -> str:
    token = secrets.token_urlsafe(32)
    session.execute(delete(AdminSession).where(AdminSession.expires_at < now))
    session.add(
        AdminSession(
            token_hash=_token_hash(token),
            username=username,
            created_at=now,
            expires_at=now + timedelta(hours=hours),
        )
    )
    return token


def session_user(session: Session, token: str | None, now: datetime) -> str | None:
    if not token:
        return None
    found = session.scalar(
        select(AdminSession).where(
            AdminSession.token_hash == _token_hash(token), AdminSession.expires_at > now
        )
    )
    return found.username if found else None


def end_session(session: Session, token: str | None) -> None:
    if token:
        session.execute(delete(AdminSession).where(AdminSession.token_hash == _token_hash(token)))


class LoginLimiter:
    """At most `per_client` failed logins per address, and `overall` in total, per window."""

    def __init__(self, per_client: int = 5, overall: int = 50, window_seconds: float = 900):
        self.per_client = per_client
        self.overall = overall
        self.window = window_seconds
        self._failures: dict[str, deque[float]] = {}
        self._all: deque[float] = deque()
        self._lock = threading.Lock()

    def _trim(self, times: deque[float], now: float) -> None:
        while times and times[0] <= now - self.window:
            times.popleft()

    def blocked(self, client: str, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        with self._lock:
            mine = self._failures.setdefault(client, deque())
            self._trim(mine, now)
            self._trim(self._all, now)
            return len(mine) >= self.per_client or len(self._all) >= self.overall

    def failed(self, client: str, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        with self._lock:
            self._failures.setdefault(client, deque()).append(now)
            self._all.append(now)

    def succeeded(self, client: str) -> None:
        with self._lock:
            self._failures.pop(client, None)
