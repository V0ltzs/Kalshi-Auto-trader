"""Event-time order-book replay with the production paper ledger and risk policy.

Candles and prints are deliberately not accepted as executable liquidity.
"""

import tempfile
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from ..database import make_database
from ..domain import Forecast, Market, PaperOrderRequest
from ..finance import conservative_for, eligible, expected_value, position_size
from ..kalshi import settlement_value
from ..paper import PaperEngine, RiskRejected

D = Decimal
FEE_TYPES = {"quadratic", "quadratic_with_maker_fees", "quadratic_with_combo_maker_fees"}


class FeeEvidence(BaseModel):
    fee_type: str
    multiplier: Decimal = Field(gt=0)
    taker_rate: Decimal = D(".07")
    effective_from: datetime
    effective_to: datetime | None = None
    source: str = Field(min_length=1)
    schedule_verified: bool = False
    event_override_history_complete: bool = False


class BookSnapshot(BaseModel):
    market: Market
    fee: FeeEvidence
    origin: Literal["actual", "fixture"]
    source: str = Field(min_length=1)
    evidence_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class Decision(BaseModel):
    decision_id: str = Field(min_length=8)
    ticker: str
    side: Literal["yes", "no"]
    decided_at: datetime
    forecast: Forecast
    features_available_at: datetime
    model_trained_at: datetime
    training_results_through: datetime
    provenance: Literal["recorded-pregame", "retrospective-imputed", "fixture"]
    evidence_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")


class Settlement(BaseModel):
    row: dict
    observed_at: datetime
    origin: Literal["actual", "fixture"]
    evidence_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class ReplayDataset(BaseModel):
    books: list[BookSnapshot]
    decisions: list[Decision]
    settlements: list[Settlement]

    @model_validator(mode="after")
    def aware(self):
        times = [b.market.observed_at for b in self.books]
        for b in self.books:
            times.extend([b.fee.effective_from, *([b.fee.effective_to] if b.fee.effective_to else [])])
        for d in self.decisions:
            times.extend(
                [d.decided_at, d.features_available_at, d.model_trained_at, d.training_results_through]
            )
        times.extend(s.observed_at for s in self.settlements)
        if any(t.tzinfo is None for t in times):
            raise ValueError("Timezone-aware replay evidence required")
        ids = [d.decision_id for d in self.decisions]
        if len(ids) != len(set(ids)):
            raise ValueError("Unique replay decision identifiers required")
        return self


def book_errors(book, now, actual):
    m, f = book.market, book.fee
    reasons = []
    if actual and book.origin != "actual":
        reasons.append("Fixture liquidity cannot establish actual execution results")
    if not m.fresh(now):
        reasons.append("Stale, future, or closed quote")
    if (
        not m.game_id
        or not m.correlation_groups
        or not m.rules_verified
        or m.notional_value != 1
        or m.market_type != "binary"
    ):
        reasons.append("Unverified contract mapping, rules, payout, or correlation metadata")
    if (
        not f.schedule_verified
        or not f.event_override_history_complete
        or f.fee_type not in FEE_TYPES
        or f.taker_rate != D(".07")
        or f.multiplier != m.fee_multiplier
        or not m.fee_verified
        or f.effective_from > m.observed_at
        or f.effective_to
        and now >= f.effective_to
    ):
        reasons.append("Applicable historical fee schedule is unverified")
    for asks, bid, ask, opposite_bid in [
        (m.yes_asks, m.yes_bid, m.yes_ask, m.no_bid),
        (m.no_asks, m.no_bid, m.no_ask, m.yes_bid),
    ]:
        if asks and (ask != min(level.price for level in asks) or opposite_bid != 1 - ask):
            reasons.append("Book depth and complementary YES/NO prices disagree")
        if ask is not None and bid is not None and ask < bid:
            reasons.append("Crossed order book")
    return list(dict.fromkeys(reasons))


def replay(
    dataset: ReplayDataset,
    initial_cash=D(1000),
    latency_ms=1000,
    require_actual=True,
    archive=None,
    depth_fraction=D(1),
    max_slippage=D(".01"),
):
    depth_fraction, max_slippage = D(str(depth_fraction)), D(str(max_slippage))
    if latency_ms < 0 or not 0 < depth_fraction <= 1 or not 0 <= max_slippage <= D(".03"):
        raise ValueError("Nonnegative latency/slippage and depth fraction in (0,1] required")
    events = []
    for b in dataset.books:
        events.append((b.market.observed_at, 0, b.market.ticker, "book", b))
    for s in dataset.settlements:
        events.append((s.observed_at, 1, s.row.get("ticker", ""), "settlement", s))
    for d in dataset.decisions:
        events.append((d.decided_at + timedelta(milliseconds=latency_ms), 2, d.decision_id, "decision", d))
    events.sort(key=lambda e: e[:3])
    if not events:
        raise ValueError("Nonempty historical evidence required")
    clock = [events[0][0]]
    books, consumed, settled, entry_contracts = {}, {}, set(), {}
    rejections, fills, path = [], [], []

    def evidence_errors(kind, digest, payload, knowledge_at):
        if not require_actual:
            return []
        if archive is None or digest is None:
            return ["Content-addressed actual evidence is missing"]
        try:
            record = archive.read(archive.directory / kind / (digest + ".json"))
            archived_payload = (
                Market.model_validate(record["payload"]).model_dump(mode="json")
                if kind == "books"
                else record["payload"]
            )
            if (
                record["kind"] != kind
                or archived_payload != payload
                or datetime.fromisoformat(record["observed_at"]) > knowledge_at
            ):
                return ["Archived evidence and replay payload or knowledge time disagree"]
        except (OSError, ValueError, KeyError):
            return ["Actual evidence is unavailable or checksum verification failed"]
        return []

    verified_books = {
        b.evidence_sha256: evidence_errors(
            "books", b.evidence_sha256, b.market.model_dump(mode="json"), b.market.observed_at
        )
        for b in dataset.books
    }

    def valid_marks(time):
        return {
            k: v.market
            for k, v in books.items()
            if not book_errors(v, time, require_actual) and not verified_books[v.evidence_sha256]
        }

    def prediction_errors(d):
        if not require_actual:
            return []
        if archive is None or d.evidence_sha256 is None:
            return ["Recorded prediction evidence is missing"]
        try:
            record = archive.read(archive.directory / "decisions" / (d.evidence_sha256 + ".json"))
            payload = record["payload"]
            if (
                payload["ticker"] != d.ticker
                or Forecast.model_validate(payload["forecast"]).model_dump(mode="json")
                != d.forecast.model_dump(mode="json")
                or payload.get("model_trained_at") != d.model_trained_at.isoformat()
                or payload.get("features_available_at") != d.features_available_at.isoformat()
                or payload.get("training_results_through") != d.training_results_through.isoformat()
                or datetime.fromisoformat(record["observed_at"]) > d.decided_at
            ):
                return ["Recorded prediction evidence disagrees with decision"]
        except (OSError, ValueError, KeyError):
            return ["Prediction evidence checksum or availability failed"]
        return []

    with tempfile.TemporaryDirectory(prefix="kalshi-paper-replay-") as folder:
        engine, sessions = make_database("sqlite:///" + str(Path(folder) / "replay.db"))
        paper = PaperEngine(engine, sessions, initial_cash, clock=lambda: clock[0])
        try:
            for time, _, _, kind, item in events:
                clock[0] = time
                if kind == "book":
                    prior = books.get(item.market.ticker)
                    if prior and item.market.observed_at == prior.market.observed_at:
                        if item.market.model_dump() != prior.market.model_dump():
                            raise ValueError("Conflicting snapshots at the same quote timestamp")
                        continue  # Duplicate archives cannot replenish displayed liquidity.
                    books[item.market.ticker] = item
                    for side in ["yes", "no"]:
                        consumed[(item.market.ticker, side)] = 0
                elif kind == "settlement":
                    evidence = evidence_errors("settlements", item.evidence_sha256, item.row, time)
                    if evidence:
                        rejections.append({"ticker": item.row.get("ticker"), "reasons": evidence})
                        continue
                    if require_actual and item.origin != "actual":
                        rejections.append(
                            {"ticker": item.row.get("ticker"), "reasons": ["Fixture settlement rejected"]}
                        )
                        continue
                    value = settlement_value(item.row, item.row.get("ticker"), now=time)
                    settled_at = datetime.fromisoformat(item.row["settlement_ts"].replace("Z", "+00:00"))
                    if settled_at > time:
                        raise ValueError("Settlement cannot be known before exchange settlement time")
                    settled.add(item.row["ticker"])
                    for trade in paper.history():
                        if trade["ticker"] == item.row["ticker"] and trade["status"] == "open":
                            original = entry_contracts[trade["request_id"]]
                            rules = (
                                item.row.get("rules_primary", "") + "\n" + item.row.get("rules_secondary", "")
                            )
                            if require_actual and (
                                item.row.get("event_ticker") != original.event_ticker
                                or rules != original.rules
                            ):
                                raise ValueError("Replay settlement event/rules conflict with original book")
                            paper.settle_value(trade["request_id"], value)
                else:
                    d = item
                    reasons = prediction_errors(d)
                    if require_actual and d.provenance != "recorded-pregame":
                        reasons.append(
                            "Recorded pregame prediction required; imputed retrospective history is insufficient"
                        )
                    if (
                        d.forecast.timestamp > d.decided_at
                        or d.features_available_at > d.forecast.timestamp
                        or d.model_trained_at > d.forecast.timestamp
                        or d.training_results_through >= d.decided_at
                    ):
                        reasons.append("Look-ahead in forecast, features, or model training")
                    b = books.get(d.ticker)
                    if not b:
                        reasons.append("No observed executable order book")
                    else:
                        reasons.extend(verified_books[b.evidence_sha256])
                        reasons.extend(book_errors(b, time, require_actual))
                        reasons.extend(eligible(b.market, d.forecast, d.side, time))
                        prior = [
                            q
                            for q in dataset.books
                            if q.market.ticker == d.ticker and q.market.observed_at <= d.decided_at
                        ]
                        reference = max(prior, key=lambda q: q.market.observed_at) if prior else None
                        if not reference:
                            reasons.append("Decision-time executable book is missing")
                        else:
                            before = reference.market.yes_ask if d.side == "yes" else reference.market.no_ask
                            after = b.market.yes_ask if d.side == "yes" else b.market.no_ask
                            if before is None or after is None or after > before + max_slippage:
                                reasons.append("Price change exceeds paper slippage limit")
                            if any(
                                getattr(reference.market, k) != getattr(b.market, k)
                                for k in ["event_ticker", "game_id", "rules"]
                            ):
                                reasons.append("Contract identity/rules changed during latency")
                    if d.ticker in settled:
                        reasons.append("Market already settled")
                    if reasons:
                        rejections.append(
                            {"decision_id": d.decision_id, "reasons": list(dict.fromkeys(reasons))}
                        )
                        continue
                    m = b.market
                    # Repeated decisions cannot refill the same observed displayed liquidity.
                    levels = m.yes_asks if d.side == "yes" else m.no_asks
                    available = (
                        max(0, int(levels[0].quantity * depth_fraction) - consumed[(d.ticker, d.side)])
                        if levels
                        else 0
                    )
                    snap = paper.mark_positions(valid_marks(time))
                    p = conservative_for(d.forecast, d.side)
                    ask = m.yes_ask if d.side == "yes" else m.no_ask
                    qty = position_size(
                        ask, p, [paper.permitted_budget(snap, m)], available, m.fee_multiplier
                    )
                    if (
                        snap["halted"]
                        or not qty
                        or expected_value(p, ask, qty, m.fee_multiplier)["expected_roi"]
                        < snap["risk_policy"]["minimum_roi"]
                    ):
                        rejections.append(
                            {
                                "decision_id": d.decision_id,
                                "reasons": ["Risk halt, exposure, liquidity, or net ROI limit"],
                            }
                        )
                        continue
                    try:
                        trade = paper.fill(
                            PaperOrderRequest(
                                request_id=d.decision_id,
                                ticker=d.ticker,
                                side=d.side,
                                quantity=qty,
                                limit_price=ask,
                            ),
                            m,
                            d.forecast,
                        )
                        consumed[(d.ticker, d.side)] += trade["quantity"]
                        entry_contracts[d.decision_id] = m
                        fills.append(trade)
                    except RiskRejected as e:
                        rejections.append({"decision_id": d.decision_id, "reasons": [str(e)]})
                snap = paper.mark_positions(valid_marks(time))
                path.append(
                    {
                        "timestamp": time.isoformat(),
                        "equity": str(snap["equity"]),
                        "drawdown": str(snap["daily_drawdown_fraction"]),
                        "exposure": str(snap["exposure"]),
                        "halted": snap["halted"],
                    }
                )
            portfolio = paper.portfolio()
            history = paper.history()
            completed = bool(history) and all(t["status"] == "settled" for t in history)
            return {
                "mode": "paper",
                "live_enabled": False,
                "evidence_mode": "actual-recorded" if require_actual else "fixture-only",
                "latency_ms": latency_ms,
                "depth_fraction": str(depth_fraction),
                "max_slippage_per_contract": str(max_slippage),
                "decisions": len(dataset.decisions),
                "fills": len(history),
                "fees": str(sum((t["fees"] for t in history), D(0))),
                "fee_basis": "Verified applicable schedule, calculated per fill; no actual account fees claimed",
                "settled_trades": sum(t["status"] == "settled" for t in history),
                "complete_settlement_coverage": completed,
                "net_profit_after_entry_fees": str(portfolio["realized_pnl"]) if completed else None,
                "return_on_initial_cash": str(portfolio["realized_pnl"] / initial_cash)
                if completed
                else None,
                "portfolio": {k: str(v) if isinstance(v, D) else v for k, v in portfolio.items()},
                "equity_path": path,
                "rejections": rejections,
                "trades": history,
                "profitability_supported": False,
                "limitations": [
                    "Displayed-book replay assumes liquidity survives latency; queue priority and hidden cancellations are unknown",
                    "No maker fills, hedge netting, or inferred candle depth",
                    "Small or zero selected samples cannot support strategy profitability",
                ],
            }
        finally:
            engine.dispose()
