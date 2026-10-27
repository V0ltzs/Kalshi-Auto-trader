"""Resolve fee changes at quote time, without applying today's fees to older trades."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from ..kalshi import DataUnavailable
from .replay import FEE_TYPES, FeeEvidence

FEE_DOCUMENT = {
    "source": "https://kalshi.com/docs/kalshi-fee-schedule.pdf",
    "sha256": "c326a69f596a11e8f8be2620402d39a8d4823920c21cc97c93a114d862699601",
    "published_effective_date": "2026-07-07",
    "effective_from": "2026-07-08T00:00:00Z",
    "coverage_note": "The document has a date without timezone; coverage starts the next UTC day conservatively",
    "verified_through_exclusive": "2026-10-14T00:00:00Z",
    "taker_rate": "0.07",
    "settlement_fee": "0",
    "rounding": "PDF prose says centicent; examples use cent ceilings. Paper costs use conservative cent ceilings; actual paid fees unavailable.",
}


def recorded_fee(market):
    """Contemporaneous proof for this recorded book, never retroactive PDF coverage."""
    checked = market.fee_document_verified_at
    if (
        market.quote_source != "kalshi-public-rest"
        or not market.fee_verified
        or market.fee_type not in FEE_TYPES
        or market.fee_document_sha256 != FEE_DOCUMENT["sha256"]
        or checked is None
        or checked.tzinfo is None
        or not 0 <= (market.observed_at - checked).total_seconds() < 3600
    ):
        raise DataUnavailable("Contemporaneous reviewed fee document and current fee metadata required")
    return FeeEvidence(
        fee_type=market.fee_type,
        multiplier=market.fee_multiplier,
        effective_from=market.observed_at,
        effective_to=checked + timedelta(hours=1),
        source=FEE_DOCUMENT["source"] + "#sha256=" + FEE_DOCUMENT["sha256"] + ";recorded-current-book",
        schedule_verified=True,
        event_override_history_complete=True,
    )


def fee_at(time, series_ticker, event_ticker, series_changes, event_changes, event_history_complete):
    if time.tzinfo is None or not event_history_complete:
        raise DataUnavailable("Aware quote time and complete event fee history required")
    effective = datetime.fromisoformat(FEE_DOCUMENT["effective_from"].replace("Z", "+00:00"))
    verified_end = datetime.fromisoformat(FEE_DOCUMENT["verified_through_exclusive"].replace("Z", "+00:00"))
    if not effective <= time < verified_end:
        raise DataUnavailable("Quote lies outside verified historical base fee document coverage")

    def select(rows, key, identity):
        selected = []
        future = []
        for row in rows:
            if row.get(key) != identity:
                raise DataUnavailable("Fee change identity mismatch")
            stamp = datetime.fromisoformat(row["scheduled_ts"].replace("Z", "+00:00"))
            if stamp.tzinfo is None:
                raise DataUnavailable("Aware fee change timestamps required")
            (selected if stamp <= time else future).append((stamp, row))
        selected.sort(key=lambda r: r[0])
        if any(a[0] == b[0] and a[1] != b[1] for a, b in zip(selected[:-1], selected[1:], strict=True)):
            raise DataUnavailable("Conflicting simultaneous fee changes")
        return selected[-1] if selected else None, min((t for t, _ in future), default=None)

    series, series_end = select(series_changes, "series_ticker", series_ticker)
    event, event_end = select(event_changes, "event_ticker", event_ticker)
    if any(r.get("series_ticker") != series_ticker for r in event_changes):
        raise DataUnavailable("Event fee series identity mismatch")
    if series is None:
        raise DataUnavailable("No applicable series fee history; current fee fallback prohibited")
    kind, multiplier = series[1].get("fee_type"), series[1].get("fee_multiplier")
    if event:
        kind = event[1].get("fee_type_override") or kind
        override = event[1].get("fee_multiplier_override")
        multiplier = override if override is not None else multiplier
    if kind not in FEE_TYPES or multiplier is None or Decimal(str(multiplier)) <= 0:
        raise DataUnavailable("Unsupported historical fee type or multiplier")
    return FeeEvidence(
        fee_type=kind,
        multiplier=Decimal(str(multiplier)),
        effective_from=max(effective, series[0], event[0] if event else datetime.min.replace(tzinfo=UTC)),
        effective_to=min([t for t in [series_end, event_end, verified_end] if t]),
        source=FEE_DOCUMENT["source"] + "#sha256=" + FEE_DOCUMENT["sha256"],
        schedule_verified=True,
        event_override_history_complete=True,
    )
