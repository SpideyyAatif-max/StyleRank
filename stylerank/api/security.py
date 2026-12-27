"""Passwords, login cookies and the limit on repeated login attempts."""
import base64
import hashlib
import hmac
import re
import secrets
import time
from collections import deque
from threading import Lock

import jwt

COOKIE = "stylerank_session"
SESSION_SECONDS = 7 * 24 * 3600
_N, _R, _P = 2**14, 8, 5  # scrypt cost: about 16 MB of memory per check


def check_new_account(email: str, password: str) -> str:
    """Return the tidy email, or raise ValueError with a message people can act on."""
    email = email.strip().lower()
    if len(email) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise ValueError("Enter a full email address, such as name@example.com.")
    if not 10 <= len(password) <= 128:
        raise ValueError("Use a password of 10 to 128 characters.")
    return email


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p, maxmem=64 * 1024 * 1024)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    encoded = [base64.b64encode(b).decode() for b in (salt, _scrypt(password, salt, _N, _R, _P))]
    return f"scrypt${_N}${_R}${_P}${encoded[0]}${encoded[1]}"


# Checked when an email is unknown, so the reply takes as long as for a known one.
_DUMMY = hash_password(secrets.token_urlsafe())


def password_matches(password: str, stored: str | None) -> bool:
    usable = bool(stored) and stored.startswith("scrypt$")
    _, n, r, p, salt, expected = (stored if usable else _DUMMY).split("$")
    actual = _scrypt(password, base64.b64decode(salt), int(n), int(r), int(p))
    return hmac.compare_digest(actual, base64.b64decode(expected)) and usable


def make_token(user_id: int, secret: str) -> str:
    return jwt.encode({"sub": str(user_id), "exp": int(time.time()) + SESSION_SECONDS}, secret, "HS256")


def read_token(token: str, secret: str) -> int | None:
    try:
        claims = jwt.decode(token, secret, ["HS256"], options={"require": ["sub", "exp"]})
        return int(claims["sub"])
    except (jwt.InvalidTokenError, ValueError):
        return None


class AttemptLimit:
    """Allow a number of attempts per key within a time window. Kept in memory, so per server process."""

    def __init__(self, attempts: int, seconds: float):
        self.attempts, self.seconds = attempts, seconds
        self._seen: dict[str, deque[float]] = {}
        self._lock = Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            if len(self._seen) > 10_000:
                self._seen = {k: v for k, v in self._seen.items() if v[-1] > now - self.seconds}
            times = self._seen.setdefault(key, deque())
            while times and times[0] <= now - self.seconds:
                times.popleft()
            if len(times) >= self.attempts:
                return False
            times.append(now)
            return True

    def clear(self, key: str) -> None:
        with self._lock:
            self._seen.pop(key, None)
