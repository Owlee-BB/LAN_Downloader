"""Admin login with lockout, and signed session cookies."""
from __future__ import annotations

import hmac
import time

from itsdangerous import BadSignature, URLSafeTimedSerializer

COOKIE = "lan_admin"
SESSION_SECONDS = 8 * 3600
MAX_FAILURES = 5
LOCK_SECONDS = 5 * 60


class AdminAuth:
    def __init__(self, user: str, password: str, secret: str) -> None:
        self.user, self.password = user, password
        self._signer = URLSafeTimedSerializer(secret, salt="lan-downloader-admin")
        self.failures = 0
        self.locked_until = 0.0

    def lock_remaining(self, now: float | None = None) -> int:
        now = time.time() if now is None else now
        return max(0, int(self.locked_until - now + 0.999))

    def login(self, user: str, password: str, now: float | None = None) -> str:
        """Return 'ok', 'bad' or 'locked'. Five failures lock logins for five minutes."""
        now = time.time() if now is None else now
        if self.lock_remaining(now):
            return "locked"
        good = hmac.compare_digest(user.encode(), self.user.encode()) & \
            hmac.compare_digest(password.encode(), self.password.encode())
        if good:
            self.failures = 0
            return "ok"
        self.failures += 1
        if self.failures >= MAX_FAILURES:
            self.failures = 0
            self.locked_until = now + LOCK_SECONDS
            return "locked"
        return "bad"

    def make_token(self) -> str:
        return self._signer.dumps({"u": self.user})

    def valid(self, token: str | None) -> bool:
        if not token:
            return False
        try:
            data = self._signer.loads(token, max_age=SESSION_SECONDS)
        except BadSignature:
            return False
        return isinstance(data, dict) and data.get("u") == self.user
