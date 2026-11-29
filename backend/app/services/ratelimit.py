"""In-process sliding-window rate limiter with a bounded key store (R-SEC-03, single worker per R-PLAT-02.3)."""
from __future__ import annotations

import threading
import time
from collections import OrderedDict, deque


class Limiter:
    def __init__(self, max_keys: int = 20_000):
        self._d: OrderedDict[str, deque[float]] = OrderedDict()
        self._lock = threading.Lock()
        self._max = max_keys

    def hit(self, key: str, per_min: int, per_hour: int | None = None) -> bool:
        """Record an attempt; return False (and do not count it) when a limit is exceeded."""
        now = time.time()
        with self._lock:
            q = self._d.get(key)
            if q is None:
                q = self._d[key] = deque()
                while len(self._d) > self._max:
                    self._d.popitem(last=False)
            else:
                self._d.move_to_end(key)
            while q and now - q[0] > 3600:
                q.popleft()
            minute = sum(1 for t in q if now - t <= 60)
            if minute >= per_min or (per_hour is not None and len(q) >= per_hour):
                return False
            q.append(now)
            return True

    def reset(self) -> None:
        with self._lock:
            self._d.clear()


limiter = Limiter()
