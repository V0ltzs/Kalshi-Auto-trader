"""Bounded process-local administrative rate limits; authenticated STOP never waits."""

import math
import threading
import time
from collections import deque


class AdminLimits:
    def __init__(self, clock=time.monotonic, window=60, mutations=60, failures=20):
        self.clock, self.window = clock, window
        self.limits = {"mutation": mutations, "failure": failures}
        self.events = {kind: deque() for kind in self.limits}
        self.lock = threading.Lock()

    def retry_after(self, kind):
        with self.lock:
            now = self.clock()
            events = self.events[kind]
            while events and events[0] <= now - self.window:
                events.popleft()
            if len(events) >= self.limits[kind]:
                return max(1, math.ceil(events[0] + self.window - now))
            events.append(now)
            return 0


async def is_stopping(request):
    if request.url.path in {"/api/emergency-stop", "/api/scanner/stop"}:
        return True
    if request.url.path in {"/api/bot", "/api/learning/control", "/api/learning/training-control"}:
        try:
            body = await request.json()
            return isinstance(body, dict) and body.get("enabled") is False
        except ValueError:
            return False
    return False
