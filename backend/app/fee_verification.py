"""Recheck the reviewed fee PDF; a changed document requires human schedule review."""

import asyncio
import hashlib

import httpx

from .domain import utcnow
from .kalshi import DataUnavailable
from .research.fees import FEE_DOCUMENT


class FeeVerifier:
    def __init__(self, transport=None, expected_sha256=FEE_DOCUMENT["sha256"], clock=utcnow):
        self.client = httpx.AsyncClient(timeout=20, follow_redirects=False, transport=transport)
        self.expected_sha256, self.clock = expected_sha256, clock
        self.checked_at = None
        self.lock = asyncio.Lock()

    async def verify(self):
        async with self.lock:
            now = self.clock()
            if self.checked_at and 0 <= (now - self.checked_at).total_seconds() < 3600:
                return self.checked_at
            try:
                response = await self.client.get(FEE_DOCUMENT["source"])
            except httpx.HTTPError:
                raise DataUnavailable("Fee document unavailable; verified paper costs required") from None
            if (
                response.status_code != 200
                or hashlib.sha256(response.content).hexdigest() != self.expected_sha256
            ):
                raise DataUnavailable("Fee document changed or unavailable; manual schedule review required")
            self.checked_at = self.clock()
            return self.checked_at

    async def close(self):
        await self.client.aclose()
