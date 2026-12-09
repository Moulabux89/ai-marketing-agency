"""Password hashing, login tokens and login rate limiting."""
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from threading import Lock

import bcrypt
import jwt

from .config import get_settings

ALGORITHM = "HS256"
# Compared against when the email is unknown, so both cases take similar time.
DUMMY_HASH = bcrypt.hashpw(b"not-a-real-password", bcrypt.gensalt()).decode()


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, password_hash: str) -> bool:
    raw = password.encode()
    return len(raw) <= 72 and bcrypt.checkpw(raw, password_hash.encode())


def create_token(user_id: str) -> str:
    settings = get_settings()
    issued = datetime.now(timezone.utc)
    claims = {"sub": user_id, "iat": issued,
              "exp": issued + timedelta(minutes=settings.access_token_minutes)}
    return jwt.encode(claims, settings.secret_key.get_secret_value(), algorithm=ALGORITHM)


def read_token(token: str) -> str | None:
    try:
        claims = jwt.decode(token, get_settings().secret_key.get_secret_value(),
                            algorithms=[ALGORITHM], options={"require": ["sub", "exp"]})
    except jwt.InvalidTokenError:
        return None
    return claims["sub"]


class RateLimiter:
    """Sliding-window limiter held in memory.

    Works for one server process. Step 7 moves it to Redis so that several
    processes share the same counters.
    """

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def allow(self, key: str, limit: int, window: int) -> bool:
        current = time.monotonic()
        with self._lock:
            hits = self._hits[key]
            while hits and current - hits[0] >= window:
                hits.popleft()
            if len(hits) >= limit:
                return False
            hits.append(current)
            return True

    def reset(self, key: str | None = None) -> None:
        with self._lock:
            if key is None:
                self._hits.clear()
            else:
                self._hits.pop(key, None)


login_limiter = RateLimiter()
seo_limiter = RateLimiter()  # website audits per organization
site_audit_limiter = RateLimiter()  # whole-site audits per organization
