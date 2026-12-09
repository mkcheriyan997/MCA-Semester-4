"""Sliding-window rate limiter (per process).

Limitation (documented): counters live in the API process. A multi-worker or
multi-host deployment needs a shared store; the persistent per-account lockout in the
users table covers the restart/multi-process gap for password guessing.
"""

from __future__ import annotations

import threading
from collections import defaultdict, deque

from app.core.clock import Clock, SystemClock


class RateLimiter:
    def __init__(self, clock: Clock | None = None):
        self._clock = clock or SystemClock()
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def hit(self, key: str, limit: int, window_s: int) -> bool:
        """Record an attempt; return False if the limit is already reached."""
        now = self._clock.now().timestamp()
        with self._lock:
            q = self._hits[key]
            while q and q[0] <= now - window_s:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(now)
            return True

    def reset(self, key: str | None = None) -> None:
        with self._lock:
            if key is None:
                self._hits.clear()
            else:
                self._hits.pop(key, None)
