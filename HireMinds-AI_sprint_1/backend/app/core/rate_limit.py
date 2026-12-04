"""
Small in-memory sliding-window limiter for login and password-reset requests.

It is per process: with several API workers each keeps its own counts, so the
effective limit is workers x limit. That still blunts online password guessing; put
a shared limiter (a reverse proxy rule or Redis) in front for a hard guarantee.
"""
from __future__ import annotations

import threading
import time
from collections import deque
from typing import Deque, Dict, Optional


class SlidingWindowLimiter:
    def __init__(self, clock=time.monotonic) -> None:
        self._events: Dict[str, Deque[float]] = {}
        self._lock = threading.Lock()
        self._clock = clock

    def _prune(self, key: str, window: float) -> Deque[float]:
        events = self._events.setdefault(key, deque())
        cutoff = self._clock() - window
        while events and events[0] <= cutoff:
            events.popleft()
        if not events:
            self._events.pop(key, None)
            return deque()
        return events

    def retry_after(self, key: str, limit: int, window: float) -> int:
        """Seconds until ``key`` may try again; 0 when it is under the limit."""
        with self._lock:
            events = self._prune(key, window)
            if len(events) < limit:
                return 0
            return max(1, int(events[0] + window - self._clock()) + 1)

    def record(self, key: str, window: float) -> None:
        with self._lock:
            self._prune(key, window)
            self._events.setdefault(key, deque()).append(self._clock())

    def reset(self, key: str) -> None:
        with self._lock:
            self._events.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._events.clear()


login_limiter = SlidingWindowLimiter()
reset_limiter = SlidingWindowLimiter()


def client_ip(request) -> str:
    """The socket peer. X-Forwarded-For is deliberately NOT trusted: a client could forge it."""
    client: Optional[object] = getattr(request, "client", None)
    return getattr(client, "host", None) or "unknown"
