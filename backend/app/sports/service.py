import asyncio
import json
import time
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import select

from ..database import FeedRun
from ..kalshi import DataUnavailable
from ..valuation import aware
from .history import download_history, download_nba_archive, download_public_stats
from .providers import SportsDataIO, TheOddsAPI
from .store import SportsStore


class SportsService:
    def __init__(self, settings, sessions):
        self.settings = settings
        self.store = SportsStore(sessions)
        self.lock = asyncio.Lock()
        self.last_licensed_refresh = None
        self.last_result = {}
        self.last_refresh_ms = None

    def provider_due(self, source):
        from ..domain import utcnow

        with self.store.sessions() as s:
            row = s.scalar(
                select(FeedRun).where(FeedRun.source == source).order_by(FeedRun.id.desc()).limit(1)
            )
        raw = json.loads(row.metadata_json) if row else {}
        retry = raw.get("retry_at")
        return not retry or aware(datetime.fromisoformat(retry)) <= utcnow()

    def provider_failure(self, source, message, provider):
        from ..domain import utcnow

        health = provider.last_health
        delay = max(300, health.get("retry_after_seconds") or 0)
        if "quota_exhausted" in message or "entitlement" in message or "missing" in message:
            delay = max(delay, 21600)
        elif health.get("http_status") in [401, 403]:
            delay = max(delay, 3600)
        self.store.failure(
            source, message, {**health, "retry_at": (utcnow() + timedelta(seconds=delay)).isoformat()}
        )

    async def refresh_due(self):
        from ..domain import utcnow

        if not self.settings.sportsdataio_api_key and not self.settings.odds_api_key:
            return False
        if self.last_licensed_refresh and (utcnow() - self.last_licensed_refresh).total_seconds() < 300:
            return False
        await self.refresh(include_history=False)
        return True

    async def refresh(self, include_history=True):
        started = time.perf_counter()
        async with self.lock:
            result = {}
            if include_history:
                for league in ("NFL", "NBA"):
                    source = "public-history-" + league
                    try:
                        directory = Path(self.settings.research_directory) / "raw"
                        games, meta = await (
                            download_nba_archive(directory)
                            if league == "NBA"
                            else download_history(league, directory)
                        )
                        self.store.save("game", games, source, meta)
                        result[source] = {
                            "status": "ok",
                            "games": len(games),
                            "last_result_date": meta["last_result_date"],
                        }
                        last_season = max(g.season for g in games if g.status == "final")
                        stats, stats_meta = await download_public_stats(league, last_season, directory)
                        self.store.save("stats", stats, "public-stats-" + league, stats_meta)
                    except (DataUnavailable, ValueError, KeyError) as exc:
                        self.store.failure(source, str(exc))
                        result[source] = {"status": "unavailable", "error": str(exc)}
            sdio = SportsDataIO(
                self.settings.sportsdataio_api_key, self.settings.sportsdataio_production_access
            )
            odds = TheOddsAPI(self.settings.odds_api_key)
            try:
                from ..domain import utcnow

                today = utcnow()
                for league in ("NFL", "NBA"):
                    season = today.year if league == "NFL" or today.month < 7 else today.year + 1
                    source = "sportsdataio-" + league
                    try:
                        if not self.provider_due(source):
                            raise DataUnavailable(
                                "Provider backoff active; previous failure/entitlement remains BLOCKED"
                            )
                        games, stats, injuries = await sdio.fetch(league, season)
                        self.store.save("game", games, source)
                        self.store.save("stats", stats, source)
                        self.store.save("injury", injuries, source)
                        result[source] = {
                            "status": "ok",
                            "games": len(games),
                            "teams": len(stats),
                            "players": len(injuries),
                        }
                    except (DataUnavailable, ValueError, KeyError) as exc:
                        # Schema errors are described without raw payloads or credential-bearing URLs.
                        message = (
                            str(exc)
                            if isinstance(exc, DataUnavailable)
                            else "Provider schema validation failed"
                        )
                        if not message.startswith("Provider backoff"):
                            self.provider_failure(source, message, sdio)
                        result[source] = {"status": "unavailable", "error": message}
                    try:
                        if not self.provider_due("the-odds-api-" + league):
                            raise DataUnavailable(
                                "Provider backoff active; previous quota/access failure remains BLOCKED"
                            )
                        quotes = await odds.fetch(league)
                        health = dict(odds.last_health)
                        if (health.get("quota") or {}).get("remaining") == 0:
                            health["retry_at"] = (utcnow() + timedelta(hours=6)).isoformat()
                        self.store.save("odds", quotes, "the-odds-api-" + league, health)
                        result["odds-" + league] = {"status": "ok", "quotes": len(quotes)}
                    except (DataUnavailable, ValueError, KeyError) as exc:
                        message = (
                            str(exc) if isinstance(exc, DataUnavailable) else "Odds schema validation failed"
                        )
                        if not message.startswith("Provider backoff"):
                            self.provider_failure("the-odds-api-" + league, message, odds)
                        result["odds-" + league] = {"status": "unavailable", "error": message}
            finally:
                await sdio.close()
                await odds.close()
            from ..domain import utcnow

            self.last_licensed_refresh = utcnow()
            self.last_result = result
            self.last_refresh_ms = (time.perf_counter() - started) * 1000
            return result
