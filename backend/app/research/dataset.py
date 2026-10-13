"""Join recorded books/predictions with public fee and settlement evidence."""

from datetime import datetime

from ..domain import Market
from ..kalshi import DataUnavailable
from .fees import FEE_DOCUMENT, fee_at
from .history import collect_history
from .replay import BookSnapshot, Decision, FeeEvidence, ReplayDataset, Settlement


async def export_recorded(client, archive, tickers, side="yes"):
    books, decisions, settlements = [], [], []
    recorded = [
        archive.read(path) | {"sha256": path.stem}
        for path in (archive.directory / "decisions").glob("*.json")
    ]
    for ticker in tickers:
        candidates = [
            r
            for r in recorded
            if r["payload"].get("ticker") == ticker
            and r["payload"].get("provenance") == "recorded-pregame"
            and r["payload"].get("features_available_at")
        ]
        if not candidates:
            raise DataUnavailable("No complete recorded pregame evidence for " + ticker)
        record = max(candidates, key=lambda r: r["observed_at"])
        p = record["payload"]
        book_digest = p["book_sha256"]
        book_record = archive.read(archive.directory / "books" / (book_digest + ".json"))
        market = Market.model_validate(book_record["payload"])
        history = await collect_history(client, archive, ticker, hours=1)
        series_rows = archive.read(history["evidence"]["series_fees"]["file"])["payload"][
            "series_fee_change_arr"
        ]
        event_rows = archive.read(history["evidence"]["event_fees"]["file"])["payload"]["event_fee_changes"]
        try:
            fee = fee_at(
                market.observed_at, ticker.split("-")[0], market.event_ticker, series_rows, event_rows, True
            )
        except DataUnavailable:
            # Preserve the coverage gap; replay will reject this quote rather than
            # borrowing today's multiplier for an unverified historical schedule.
            fee = FeeEvidence(
                fee_type=market.fee_type or "unknown",
                multiplier=market.fee_multiplier,
                effective_from=market.observed_at,
                source=FEE_DOCUMENT["source"],
                schedule_verified=False,
                event_override_history_complete=True,
            )
        books.append(
            BookSnapshot(
                market=market,
                fee=fee,
                origin="actual",
                source=book_record["source"],
                evidence_sha256=book_digest,
            )
        )
        if not p.get("model_trained_at") or not p.get("training_results_through"):
            raise DataUnavailable("Recorded model training provenance is missing")
        decisions.append(
            Decision(
                decision_id=record["sha256"] + "-" + side,
                ticker=ticker,
                side=side,
                decided_at=datetime.fromisoformat(record["observed_at"]),
                forecast=p["forecast"],
                features_available_at=p["features_available_at"],
                model_trained_at=p["model_trained_at"],
                training_results_through=p["training_results_through"],
                provenance="recorded-pregame",
                evidence_sha256=record["sha256"],
            )
        )
        evidence = history["evidence"].get("settlement")
        if evidence:
            raw = archive.read(evidence["file"])
            settlements.append(
                Settlement(
                    row=raw["payload"],
                    observed_at=raw["observed_at"],
                    origin="actual",
                    evidence_sha256=evidence["sha256"],
                )
            )
    return ReplayDataset(books=books, decisions=decisions, settlements=settlements)
