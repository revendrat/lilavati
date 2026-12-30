import math

import pytest

from lilavati.core.fixed_income import FixedIncomeEngine


def test_bond_analytics() -> None:
    # 5-year 5% annual coupon bond yielding 5% should price at 100 par
    result = FixedIncomeEngine.analyze_bond(
        face_value=100.0,
        coupon_rate=0.05,
        ytm=0.05,
        years_to_maturity=5.0,
        frequency=1,
    )

    assert result.clean_price == pytest.approx(100.0, abs=1e-4)
    # Macaulay duration for 5yr 5% par bond is ~4.545 years
    assert 4.0 < result.macaulay_duration < 5.0
    assert result.modified_duration < result.macaulay_duration
    assert result.dv01 > 0.0
    assert result.convexity > 0.0


@pytest.mark.parametrize(
    ("years_to_maturity", "frequency"),
    [(0.0, 2), (-0.1, 2), (0.2, 2), (0.04, 12)],
)
def test_bond_analytics_rejects_maturity_below_one_period(
    years_to_maturity: float, frequency: int
) -> None:
    # Maturity that leaves no whole coupon period used to end in ZeroDivisionError.
    with pytest.raises(ValueError, match="no whole coupon period"):
        FixedIncomeEngine.analyze_bond(
            face_value=100.0,
            coupon_rate=0.05,
            ytm=0.06,
            years_to_maturity=years_to_maturity,
            frequency=frequency,
        )


def test_bond_analytics_accepts_one_period_maturity() -> None:
    # 0.5 years at frequency 2 is exactly one period: price = (100 + 2.5) / (1 + 0.06 / 2).
    result = FixedIncomeEngine.analyze_bond(
        face_value=100.0, coupon_rate=0.05, ytm=0.06, years_to_maturity=0.5, frequency=2
    )
    assert result.clean_price == pytest.approx(102.5 / 1.03, rel=1e-12)


@pytest.mark.parametrize("frequency", [0, -1, -2, 1.5, 2.0, True, False])
def test_bond_analytics_rejects_invalid_frequency(frequency: object) -> None:
    with pytest.raises(ValueError, match="frequency must be a positive integer"):
        FixedIncomeEngine.analyze_bond(
            face_value=100.0,
            coupon_rate=0.05,
            ytm=0.06,
            years_to_maturity=1.0,
            frequency=frequency,  # type: ignore[arg-type]
        )


@pytest.mark.parametrize(
    ("years_to_maturity", "frequency"),
    [(0.75, 2), (1.25, 2), (0.3, 2), (1.1, 4)],
)
def test_bond_analytics_rejects_non_whole_period_maturity(
    years_to_maturity: float, frequency: int
) -> None:
    with pytest.raises(ValueError, match="not a whole number of coupon periods"):
        FixedIncomeEngine.analyze_bond(
            face_value=100.0,
            coupon_rate=0.05,
            ytm=0.06,
            years_to_maturity=years_to_maturity,
            frequency=frequency,
        )


def test_bond_analytics_whole_period_maturity_not_rounded() -> None:
    # Exactly 2 periods at frequency 2 must price as a 1-year bond, not absorb nearby maturities.
    result = FixedIncomeEngine.analyze_bond(
        face_value=100.0, coupon_rate=0.05, ytm=0.06, years_to_maturity=1.0, frequency=2
    )
    # Two semiannual coupons of 2.5 at 3% per period: 2.5/1.03 + 102.5/1.03**2
    assert result.clean_price == pytest.approx(99.04326515222924, rel=1e-12)


def test_nelson_siegel_curve_fit() -> None:
    # Upward-sloping yield curve points: 1y, 2y, 5y, 10y, 30y
    maturities = [1.0, 2.0, 5.0, 10.0, 30.0]
    yields = [0.035, 0.038, 0.042, 0.046, 0.050]

    result = FixedIncomeEngine.fit_nelson_siegel(maturities, yields)

    assert result.r_squared > 0.95
    # Long-term level beta0 should be close to 30y yield
    assert 0.03 < result.beta0_level < 0.08
    assert result.lambda_decay > 0.0


def test_merton_structural_model() -> None:
    # Firm with $100M equity value, 40% equity vol, $80M debt face value, 5% r, 1yr maturity
    result = FixedIncomeEngine.solve_merton_model(
        equity_value=100.0,
        equity_volatility=0.40,
        debt_face_value=80.0,
        risk_free_rate=0.05,
        maturity_years=1.0,
    )

    # Implied asset value should be approximately Equity + Debt (~$180M)
    assert 150.0 < result.asset_value < 200.0
    # Asset volatility should be lower than equity volatility (delevered)
    assert result.asset_volatility < 0.40
    # Distance to default should be positive for a healthy firm
    assert result.distance_to_default > 1.5
    assert 0.0 <= result.default_probability < 0.10
    assert result.theoretical_credit_spread_bps > 0.0


MERTON = {"equity_value": 300.0, "equity_volatility": 0.45, "debt_face_value": 420.0, "risk_free_rate": 0.04,
          "maturity_years": 5.0}


@pytest.mark.parametrize("name", list(MERTON))
@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
def test_merton_names_a_non_finite_input(name: str, bad: float) -> None:
    """An infinite rate gave a default probability of 0 and infinite debt a ZeroDivisionError (fixed 2026-12-30)."""
    with pytest.raises(ValueError, match=f"non-finite: {name}$"):
        FixedIncomeEngine.solve_merton_model(**{**MERTON, name: bad})


def test_merton_names_every_non_finite_input() -> None:
    with pytest.raises(ValueError, match="non-finite: equity_value, risk_free_rate$"):
        FixedIncomeEngine.solve_merton_model(**{**MERTON, "equity_value": math.nan, "risk_free_rate": math.inf})


@pytest.mark.parametrize("rate", [-200.0, 200.0])
def test_merton_refuses_a_discount_factor_out_of_range(rate: float) -> None:
    """exp(-r T) overflows (once an OverflowError) or underflows to 0 (once PD 0, as if there were no debt)."""
    with pytest.raises(ValueError, match="risk_free_rate"):
        FixedIncomeEngine.solve_merton_model(**{**MERTON, "risk_free_rate": rate})


@pytest.mark.parametrize("rate", [-0.01, 0.0, 0.25])
def test_merton_still_accepts_negative_zero_and_high_rates(rate: float) -> None:
    result = FixedIncomeEngine.solve_merton_model(**{**MERTON, "risk_free_rate": rate})
    assert 0.0 < result.default_probability < 1.0


BOND = {"face_value": 100.0, "coupon_rate": 0.05, "ytm": 0.04, "years_to_maturity": 5.0}


@pytest.mark.parametrize("name", list(BOND))
@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
def test_bond_names_a_non_finite_input(name: str, bad: float) -> None:
    """NaN in the face value, coupon or yield came back as a NaN price (fixed 2026-12-30)."""
    with pytest.raises(ValueError, match=f"non-finite: {name}$"):
        FixedIncomeEngine.analyze_bond(**{**BOND, name: bad})


@pytest.mark.parametrize(("changes", "message"), [
    ({"ytm": -2.0}, "ytm"),  # 1 + y/f = 0: a ZeroDivisionError
    ({"ytm": -5.0}, "ytm"),  # 1 + y/f < 0: discount factors of alternating sign, a price that looks computed
    ({"ytm": 1e200}, "finite"),  # an OverflowError
    ({"face_value": 0.0}, "price is zero"),  # a ZeroDivisionError
])
def test_bond_refuses_inputs_without_a_price(changes: dict[str, float], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        FixedIncomeEngine.analyze_bond(**{**BOND, **changes})


def test_bond_still_accepts_negative_yields_and_short_positions() -> None:
    long = FixedIncomeEngine.analyze_bond(**{**BOND, "ytm": -0.01})
    short = FixedIncomeEngine.analyze_bond(**{**BOND, "ytm": -0.01, "face_value": -100.0})
    by_hand = sum(2.5 * 0.995**-t for t in range(1, 11)) + 100.0 * 0.995**-10
    assert long.clean_price == pytest.approx(by_hand, rel=1e-13)
    assert short.clean_price == -long.clean_price and short.macaulay_duration == long.macaulay_duration
