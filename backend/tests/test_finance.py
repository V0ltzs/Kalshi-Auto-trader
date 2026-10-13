from datetime import timedelta
from decimal import Decimal as D

import pytest
from app.domain import Forecast, utcnow
from app.finance import eligible, expected_value, position_size, taker_fee
from app.probability import american_to_decimal, beta_forecast, calibration_metrics, devig, elo_probability


def validated(p="0.97"):
    return Forecast(
        raw_probability=D(p),
        calibrated_probability=D(p),
        conservative_probability=D(p),
        uncertainty=D(".01"),
        data_quality=95,
        model_version="TEST-ONLY",
        validated=True,
        provisional=False,
        factors=["Test fixture, not a real trained model"],
    )


def test_fee_rounding():
    assert taker_fee(1, D(".5")) == D(".02")
    assert taker_fee(100, D(".5")) == D("1.75")
    assert taker_fee(100, D(".5"), D(2)) == D("3.50")


def test_ev_exact():
    ev = expected_value(D(".97"), D(".90"), 10)
    assert ev["fees"] == D(".07")
    assert ev["expected_profit"] == D(".63")
    assert ev["capital_required"] == D("9.07")
    assert ev["break_even_probability"] == D(".907")
    assert ev["expected_roi"] == D(".63") / D("9.07")


@pytest.mark.parametrize("p,price,q", [(D("1.1"), D(".5"), 1), (D(".5"), D(0), 1), (D(".5"), D(".5"), 0)])
def test_invalid_ev(p, price, q):
    with pytest.raises(ValueError):
        expected_value(p, price, q)


def test_sizing_includes_fees_and_smallest_limit():
    assert position_size(D(".5"), D(".9"), [D(100), D("1.03")], 100) == 1
    assert position_size(D(".5"), D(".4"), [D(100)], 100) == 0
    assert position_size(D(".5"), D(".9"), [D(100)], 2) == 2
    assert position_size(D(".99"), D(1), [D(1)], 20) == 0  # Fee wipes out edge.


def test_probability_threshold_and_provisional_gate(market, forecast):
    assert "Model is provisional or unvalidated" in eligible(market, forecast)
    assert "Conservative probability below 95%" in eligible(market, validated(".9499"))
    assert "Conservative probability below 95%" not in eligible(market, validated(".95"))
    assert eligible(market, validated()) == []


def test_roi_threshold(market):
    market.yes_bid = D(".93")
    market.yes_ask = D(".95")
    assert "Net expected ROI below 2%" in eligible(market, validated(".96"))
    market.yes_bid = D(".88")
    market.yes_ask = D(".90")
    assert "Net expected ROI below 2%" not in eligible(market, validated(".96"))


def test_stale_and_unverified(market):
    market.observed_at = utcnow() - timedelta(seconds=61)
    market.fee_verified = False
    reasons = eligible(market, validated())
    assert "Market is stale, closed, or expired" in reasons
    assert "Market fee schedule is unverified" in reasons


def test_probability_utilities():
    assert elo_probability(1500, 1500) == 0.5
    assert elo_probability(1900, 1500) == pytest.approx(10 / 11)
    assert devig([2, 2]) == [0.5, 0.5]
    assert sum(devig([1.9, 1.9])) == pytest.approx(1)
    assert american_to_decimal(-200) == 1.5
    assert american_to_decimal(150) == 2.5
    assert beta_forecast(95, 5)["lower_95"] < beta_forecast(95, 5)["mean"]
    metrics = calibration_metrics([1, 0], [0.9, 0.1])
    assert metrics["brier"] == pytest.approx(0.01)
    assert metrics["count"] == 2
    with pytest.raises(ValueError):
        devig([1, 2])
    with pytest.raises(ValueError):
        calibration_metrics([], [])


def test_no_contract_uses_calibrated_complement(market):
    f = Forecast(
        raw_probability=D(".10"),
        calibrated_probability=D(".02"),
        conservative_probability=D(".01"),
        uncertainty=D(".01"),
        data_quality=95,
        model_version="TEST-NO",
        validated=True,
        provisional=False,
        factors=["Fixture"],
    )
    assert eligible(market, f, "no") == []


def test_no_side_honors_asymmetric_calibrated_uncertainty_bound():
    from app.finance import conservative_for

    f = Forecast(
        raw_probability=D(".1"),
        calibrated_probability=D(".1"),
        conservative_probability=D(".01"),
        no_conservative_probability=D(".8"),
        uncertainty=D(".5"),
        data_quality=80,
        model_version="FIXTURE",
        factors=["Fixture"],
    )
    assert conservative_for(f, "no") == D(".8")
