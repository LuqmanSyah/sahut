from collections import deque
from collections.abc import Callable
from heapq import heappop, heappush
from math import ceil
from time import monotonic
from typing import NamedTuple


class Limit(NamedTuple):
    max: int
    seconds: float


class SlidingWindow:
    def __init__(self, limit: Limit) -> None:
        self.limit = limit
        self.expires: deque[float] = deque(maxlen=limit.max)

    def record(self, now: float) -> None:
        self.expires.append(now + self.limit.seconds)

    def retry_after(self, now: float) -> float:
        if len(self.expires) < self.limit.max:
            return 0
        return self.expires[0] - now


class RateLimits:
    def __init__(self, clock: Callable[[], float] = monotonic) -> None:
        self.clock = clock
        self.windows: dict[str, SlidingWindow] = {}
        self.expirations: list[tuple[float, str]] = []

    def _prune(self, now: float) -> None:
        while self.expirations and self.expirations[0][0] <= now:
            _, key = heappop(self.expirations)
            window = self.windows[key]
            while window.expires and window.expires[0] <= now:
                window.expires.popleft()
            if window.expires:
                heappush(self.expirations, (window.expires[0], key))
            else:
                del self.windows[key]

    def retry_after(self, checks: list[tuple[str, Limit]]) -> int | None:
        now = self.clock()
        self._prune(now)
        delay = 0.0
        for key, _ in checks:
            if window := self.windows.get(key):
                delay = max(delay, window.retry_after(now))
        return ceil(delay) if delay else None

    def record(self, checks: list[tuple[str, Limit]]) -> None:
        now = self.clock()
        self._prune(now)
        for key, limit in checks:
            if key not in self.windows:
                self.windows[key] = SlidingWindow(limit)
                heappush(self.expirations, (now + limit.seconds, key))
            self.windows[key].record(now)
