from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal

from .domain import Forecast, Market, utcnow

D = Decimal
CENT = D("0.01")


def taker_fee(quantity: int, price: Decimal, multiplier: Decimal = D(1)) -> Decimal:
    """Conservative Kalshi taker fee estimate, rounded upward to the next cent.

    The July 2026 PDF's rounding prose and examples differ; cent ceilings retain
    a conservative cost bound. These are schedule estimates, not paid fees.
    Special-market schedules must be verified separately before auto eligibility.
    """
    if quantity < 0 or not 0 <= price <= 1 or multiplier <= 0:
        raise ValueError("invalid fee inputs")
    return (D("0.07") * multiplier * quantity * price * (1 - price)).quantize(CENT, rounding=ROUND_CEILING)


def expected_value(
    probability: Decimal, price: Decimal, quantity: int = 1, multiplier: Decimal = D(1)
) -> dict:
    if not 0 <= probability <= 1 or not 0 < price < 1 or quantity <= 0:
        raise ValueError("invalid expected value inputs")
    fee = taker_fee(quantity, price, multiplier)
    cost = price * quantity + fee
    ev = probability * quantity - cost
    return {
        "price": price,
        "market_implied_probability": price,
        "probability": probability,
        "break_even_probability": cost / quantity,
        "fees": fee,
        "capital_required": cost,
        "expected_profit": ev,
        "expected_roi": ev / cost,
        "maximum_gain": D(quantity) - cost,
        "maximum_loss": cost,
        "quantity": quantity,
    }


def conservative_for(forecast, side):
    if side == "yes":
        return forecast.conservative_probability
    if forecast.no_conservative_probability is not None:
        return forecast.no_conservative_probability
    return max(
        D(0),
        1
        - (
            forecast.calibrated_probability
            if forecast.calibrated_probability is not None
            else forecast.raw_probability
        )
        - forecast.uncertainty,
    )


def eligible(market: Market, forecast: Forecast, side: str = "yes", now=None) -> list[str]:
    now = now or utcnow()
    reasons = []
    price = market.yes_ask if side == "yes" else market.no_ask
    bid = market.yes_bid if side == "yes" else market.no_bid
    levels = market.yes_asks if side == "yes" else market.no_asks
    p = conservative_for(forecast, side)
    if p < D("0.95"):
        reasons.append("Conservative probability below 95%")
    if forecast.provisional or not forecast.validated or forecast.calibrated_probability is None:
        reasons.append("Model is provisional or unvalidated")
    if not 0 <= (now - forecast.timestamp).total_seconds() <= 300:
        reasons.append("Forecast is stale")
    if forecast.data_quality < 90:
        reasons.append("Data quality below 90/100")
    if not market.fresh(now):
        reasons.append("Market is stale, closed, or expired")
    if not market.fee_verified:
        reasons.append("Market fee schedule is unverified")
    if price is None or not 0 < price < 1:
        reasons.append("No executable ask")
    elif expected_value(max(D(0), p), price, multiplier=market.fee_multiplier)["expected_roi"] < D("0.02"):
        reasons.append("Net expected ROI below 2%")
    if price is None or bid is None or price < bid or price - bid > D("0.03"):
        reasons.append("Spread unavailable or greater than 3 cents")
    if not levels:
        reasons.append("No verified order book liquidity")
    return reasons


def position_size(
    price: Decimal, probability: Decimal, limits: list[Decimal], liquidity: int, multiplier: Decimal = D(1)
) -> int:
    if not 0 < price < 1 or probability <= price or not limits or liquidity <= 0:
        return 0
    budget = max(D(0), min(limits))
    high = min(liquidity, int((budget / price).to_integral_value(rounding=ROUND_FLOOR)))
    low = 0
    while low < high:
        mid = (low + high + 1) // 2
        if price * mid + taker_fee(mid, price, multiplier) <= budget:
            low = mid
        else:
            high = mid - 1
    return low if low and expected_value(probability, price, low, multiplier)["expected_profit"] > 0 else 0
