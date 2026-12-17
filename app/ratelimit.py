"""Slow down password guessing: lock a login after too many failures.

Kept in memory, so it is per API process: fine for one instance. With several
instances behind a load balancer, move this into Redis or the database.
"""

import time
from collections import deque


class LoginThrottle:
    def __init__(self, max_failures: int, window_seconds: int) -> None:
        self.max_failures = max_failures
        self.window_seconds = window_seconds
        self._failures: dict[str, deque[float]] = {}

    def _recent(self, key: str, now: float) -> deque[float]:
        failures = self._failures.setdefault(key, deque())
        while failures and now - failures[0] > self.window_seconds:
            failures.popleft()
        return failures

    def retry_after(self, key: str) -> int | None:
        """Seconds until this key may try again, or None if it is not locked."""
        now = time.monotonic()
        failures = self._recent(key, now)
        if len(failures) < self.max_failures:
            return None
        return max(1, int(self.window_seconds - (now - failures[0])))

    def failed(self, key: str) -> None:
        self._recent(key, time.monotonic()).append(time.monotonic())

    def succeeded(self, key: str) -> None:
        self._failures.pop(key, None)

    def reset(self) -> None:
        self._failures.clear()
