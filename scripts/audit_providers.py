"""Read-only licensed-provider diagnostics. Never log keys, request URLs or raw errors."""

import argparse
import asyncio
import json
from pathlib import Path

import httpx
from app.config import Settings
from app.domain import utcnow


async def audit(cfg):
    results = {
        "checked_at": utcnow().isoformat(),
        "live_enabled": False,
        "credentials_present": {
            "odds": bool(cfg.odds_api_key),
            "sportsdataio": bool(cfg.sportsdataio_api_key),
        },
        "sportsdataio_production_access_confirmed": cfg.sportsdataio_production_access,
        "checks": [],
    }
    async with httpx.AsyncClient(timeout=30, follow_redirects=False) as client:

        async def probe(provider, endpoint, url, params=None, headers=None):
            row = {"provider": provider, "endpoint": endpoint}
            try:
                response = await client.get(url, params=params, headers=headers)
                row["status"] = response.status_code
                try:
                    payload = response.json()
                except ValueError:
                    payload = None
                if isinstance(payload, dict):
                    code = payload.get("error_code")
                    if isinstance(code, str) and code in {
                        "MISSING_KEY",
                        "INVALID_KEY",
                        "OUT_OF_USAGE_CREDITS",
                        "NO_ACCESS",
                    }:
                        row["error_code"] = code
                if isinstance(payload, list):
                    row["records"] = len(payload)
                    row["explicit_scrambled_records"] = sum(
                        isinstance(r, dict) and r.get("IsScrambled") is True for r in payload
                    )
                    row["injury_status_field_records"] = sum(
                        isinstance(r, dict) and "InjuryStatus" in r for r in payload
                    )
                row["usable_for_production_injuries"] = False
            except httpx.HTTPError:
                row["status"] = "transport_unavailable"
            results["checks"].append(row)

        if cfg.odds_api_key:
            base = "https://api.the-odds-api.com/v4/sports"
            await probe("the-odds-api", "sports index", base, {"apiKey": cfg.odds_api_key})
            for league in ["americanfootball_nfl", "basketball_nba"]:
                await probe(
                    "the-odds-api",
                    league + "/odds",
                    base + "/" + league + "/odds",
                    {
                        "apiKey": cfg.odds_api_key,
                        "regions": "us",
                        "markets": "h2h",
                        "oddsFormat": "decimal",
                        "dateFormat": "iso",
                    },
                )
        if cfg.sportsdataio_api_key:
            for league in ["nfl", "nba"]:
                for endpoint in ["Teams", "Players"]:
                    await probe(
                        "sportsdataio",
                        league + "/" + endpoint,
                        f"https://api.sportsdata.io/v3/{league}/scores/json/{endpoint}",
                        headers={"Ocp-Apim-Subscription-Key": cfg.sportsdataio_api_key},
                    )
    results["limitations"] = [
        "HTTP 200 or absent scrambling flags do not establish paid nonscrambled entitlement",
        "Diagnostic player responses are not ingested or used as historical injury/lineup features",
        "Historical point-in-time injury, lineup and advanced-stat entitlement remains unverified",
    ]
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("research/phase5-providers.json"))
    args = parser.parse_args()
    result = asyncio.run(audit(Settings()))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
