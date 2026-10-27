"""Join recorded books/predictions with public fee and settlement evidence."""

from collections import Counter
from datetime import datetime

from ..domain import Market
from ..kalshi import DataUnavailable
from .fees import FEE_DOCUMENT, fee_at, recorded_fee
from .history import collect_history
from .replay import BookSnapshot, Decision, FeeEvidence, ReplayDataset, Settlement


def load_recorded_archive(archive):
    """Replay all recorded decisions, with gaps counted; never invent missing history."""
    books, decisions, settlements, gaps = [], [], [], Counter()
    for path in sorted((archive.directory / "books").glob("*.json")):
        record = archive.read(path)
        market = Market.model_validate(record["payload"])
        try:
            fee = recorded_fee(market)
        except DataUnavailable:
            gaps["books_without_contemporaneous_fee_proof"] += 1
            fee = FeeEvidence(
                fee_type=market.fee_type or "unknown",
                multiplier=market.fee_multiplier,
                effective_from=market.observed_at,
                source="Missing archived applicable fee proof",
            )
        books.append(
            BookSnapshot(
                market=market, fee=fee, origin="actual", source=record["source"], evidence_sha256=path.stem
            )
        )
    for path in sorted((archive.directory / "decisions").glob("*.json")):
        record = archive.read(path)
        p = record["payload"]
        if p.get("provenance") != "recorded-pregame":
            gaps["decisions_without_pregame_provenance"] += 1
            continue
        if not all(
            p.get(k)
            for k in ["features_available_at", "model_trained_at", "training_results_through", "book_sha256"]
        ):
            gaps["decisions_without_model_or_feature_provenance"] += 1
            continue
        for side in ["yes", "no"]:
            decisions.append(
                Decision(
                    decision_id=path.stem + "-" + side,
                    ticker=p["ticker"],
                    side=side,
                    decided_at=record["observed_at"],
                    forecast=p["forecast"],
                    features_available_at=p["features_available_at"],
                    model_trained_at=p["model_trained_at"],
                    training_results_through=p["training_results_through"],
                    provenance="recorded-pregame",
                    evidence_sha256=path.stem,
                )
            )
    for path in sorted((archive.directory / "settlements").glob("*.json")):
        record = archive.read(path)
        settlements.append(
            Settlement(
                row=record["payload"],
                observed_at=record["observed_at"],
                origin="actual",
                evidence_sha256=path.stem,
            )
        )
    coverage = {
        "recorded_books": len(books),
        "usable_recorded_side_decisions": len(decisions),
        "recorded_settlements": len(settlements),
        "gaps": dict(gaps),
        "candle_depth_imputed": False,
        "model_probabilities_imputed": False,
    }
    return ReplayDataset(books=books, decisions=decisions, settlements=settlements), coverage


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
            # Only proof archived with this exact current book can supplement
            # historical coverage. Today's multiplier never repairs old candles.
            try:
                fee = recorded_fee(market)
            except DataUnavailable:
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
