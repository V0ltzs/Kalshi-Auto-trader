import asyncio
from pathlib import Path

from ..kalshi import DataUnavailable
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

    async def refresh_due(self):
        from ..domain import utcnow

        if not self.settings.sportsdataio_api_key and not self.settings.odds_api_key:
            return False
        if self.last_licensed_refresh and (utcnow() - self.last_licensed_refresh).total_seconds() < 300:
            return False
        await self.refresh(include_history=False)
        return True

    async def refresh(self, include_history=True):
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
                        self.store.failure(source, message)
                        result[source] = {"status": "unavailable", "error": message}
                    try:
                        quotes = await odds.fetch(league)
                        self.store.save("odds", quotes, "the-odds-api-" + league)
                        result["odds-" + league] = {"status": "ok", "quotes": len(quotes)}
                    except (DataUnavailable, ValueError, KeyError) as exc:
                        message = (
                            str(exc) if isinstance(exc, DataUnavailable) else "Odds schema validation failed"
                        )
                        self.store.failure("the-odds-api-" + league, message)
                        result["odds-" + league] = {"status": "unavailable", "error": message}
            finally:
                await sdio.close()
                await odds.close()
            from ..domain import utcnow

            self.last_licensed_refresh = utcnow()
            self.last_result = result
            return result
