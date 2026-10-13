"""Conservative executable liquidation valuation, including depth and exit fees."""

from datetime import UTC
from decimal import Decimal

from .finance import taker_fee


def aware(time):
    return time.replace(tzinfo=UTC) if time.tzinfo is None else time


def liquidation(trade, market, consumed=None):
    consumed = consumed if consumed is not None else {}
    # Opposite asks are the held side's bids, exactly as in Kalshi's binary order book.
    levels = market.no_asks if trade.side == "yes" else market.yes_asks
    value = Decimal(0)
    remaining = trade.quantity
    for index, level in enumerate(sorted(levels, key=lambda x: x.price)):
        key = (market.ticker, trade.side, index)
        qty = min(remaining, max(0, level.quantity - consumed.get(key, 0)))
        if not qty:
            continue
        price = 1 - level.price
        value += max(Decimal(0), price * qty - taker_fee(qty, price, market.fee_multiplier))
        consumed[key] = consumed.get(key, 0) + qty
        remaining -= qty
        if not remaining:
            break
    # Unfillable remainder is valued at zero rather than an unexecutable midpoint.
    return value
