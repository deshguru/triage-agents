"""A cap on agent runs per hour, so that the demo can't run up a large LLM bill."""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable

HOUR = 3600


class RunLimiter:
    """At most ``max_per_hour`` runs in any 60 minutes. Refused runs don't count."""

    def __init__(self, max_per_hour: int, clock: Callable[[], float] = time.monotonic):
        self.max_per_hour = max_per_hour
        self._clock = clock
        self._started: deque[float] = deque()

    def try_acquire(self) -> bool:
        now = self._clock()
        while self._started and now - self._started[0] > HOUR:
            self._started.popleft()
        if len(self._started) >= self.max_per_hour:
            return False
        self._started.append(now)
        return True
