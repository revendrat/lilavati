"""Input validation and result shape for core/market_timing.py (numbers are checked in tests/reference)."""

from __future__ import annotations

import math

import numpy as np
import pytest

from lilavati.core.market_timing import (
    henriksson_merton_critical_values,
    henriksson_merton_regression,
    henriksson_merton_test,
    treynor_mazuy_regression,
)

X = [0.03, -0.02, 0.01, -0.04, 0.05, 0.02, -0.01, 0.04]
RP = [0.028, -0.012, 0.011, -0.018, 0.051, 0.019, -0.004, 0.039]


@pytest.mark.parametrize("fit", [treynor_mazuy_regression, henriksson_merton_regression])
def test_regression_input_checks(fit):
    with pytest.raises(ValueError, match="differ in length"):
        fit(RP[:-1], X)
    with pytest.raises(ValueError, match="NaN or infinite"):
        fit([*RP[:-1], math.nan], X)
    with pytest.raises(ValueError, match="market_excess contains NaN"):
        fit(RP, [*X[:-1], math.inf])
    with pytest.raises(ValueError, match="at least 6"):
        fit(RP[:5], X[:5])
    with pytest.raises(ValueError, match="cov_type"):
        fit(RP, X, cov_type="HAC")
    with pytest.raises(ValueError, match="one-dimensional"):
        fit(np.ones((8, 2)), X)


def test_henriksson_merton_regression_needs_both_up_and_down_markets():
    up_only = [abs(v) + 0.001 for v in X]
    with pytest.raises(ValueError, match="collinear"):
        henriksson_merton_regression(RP, up_only)


def test_treynor_mazuy_needs_three_distinct_market_returns():
    two_values = [0.02, -0.02] * 4
    with pytest.raises(ValueError, match="collinear"):
        treynor_mazuy_regression(RP, two_values)


def test_a_single_down_month_is_refused_with_robust_errors():
    # The put term fits the only down month exactly, so its residual is zero and HC1 understated the error: over
    # 500 samples without timing the default test found timing in 43 per cent of them at the 5 per cent level.
    one_down = [0.03, 0.02, 0.01, -0.04, 0.05, 0.02, 0.01, 0.04]
    for kwargs in ({}, {"cov_type": "HC3"}, {"cov_type": "HAC", "hac_lags": 1}):
        with pytest.raises(ValueError, match="observation 3 .* fitted exactly"):
            henriksson_merton_regression(RP, one_down, **kwargs)
    assert henriksson_merton_regression(RP, one_down, cov_type="nonrobust").standard_errors["timing"] > 0


def test_regression_result_fields():
    hm = henriksson_merton_regression(RP, X, cov_type="nonrobust")
    assert hm.model == "henriksson_merton" and hm.n_obs == 8 and hm.cov_type == "nonrobust"
    assert hm.down_market_beta == pytest.approx(hm.beta - hm.timing)
    assert set(hm.standard_errors) == set(hm.t_statistics) == set(hm.p_values) == {"alpha", "beta", "timing"}
    tm = treynor_mazuy_regression(RP, X)
    assert tm.model == "treynor_mazuy" and tm.down_market_beta is None and tm.cov_type == "HC1"


def test_forecast_test_input_checks():
    with pytest.raises(ValueError, match="must be 0 or 1"):
        henriksson_merton_test([1, 0, 2], [0.01, -0.01, 0.02])
    with pytest.raises(ValueError, match="must be 0 or 1"):
        henriksson_merton_test([1, 0, 0.5], [0.01, -0.01, 0.02])
    with pytest.raises(ValueError, match="differ in length"):
        henriksson_merton_test([1, 0], [0.01, -0.01, 0.02])
    with pytest.raises(ValueError, match="at least one down market"):
        henriksson_merton_test([1, 0, 1], [0.01, 0.02, 0.03])
    with pytest.raises(ValueError, match="NaN"):
        henriksson_merton_test([1, 0, 1], [0.01, math.nan, -0.03])


def test_forecast_test_accepts_booleans():
    res = henriksson_merton_test([True, False, True, False], [0.01, -0.01, 0.02, 0.03])
    assert (res.correct_down, res.incorrect_up, res.forecasts_down) == (1, 1, 2)
    assert res.p1 == 1.0 and res.p2 == pytest.approx(2 / 3)


def test_critical_value_input_checks():
    with pytest.raises(ValueError, match="confidence"):
        henriksson_merton_critical_values(50, 25, 25, 1.0)
    with pytest.raises(ValueError, match="confidence"):
        henriksson_merton_critical_values(50, 25, 25, math.nan)
    with pytest.raises(ValueError, match="down_markets"):
        henriksson_merton_critical_values(50, 0, 25)
    with pytest.raises(ValueError, match="forecasts_down"):
        henriksson_merton_critical_values(50, 25, 51)
    with pytest.raises(ValueError, match="integer"):
        henriksson_merton_critical_values(50.0, 25, 25)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="limited to 5000"):
        henriksson_merton_critical_values(5001, 2500, 2500)


def test_two_tail_values_bracket_the_one_tail_value():
    cv = henriksson_merton_critical_values(100, 50, 50, 0.99)
    assert cv.one_tail == 32
    assert cv.two_tail_upper is not None and cv.two_tail_upper >= cv.one_tail
    assert cv.two_tail_lower == 50 - cv.two_tail_upper  # this design is symmetric about 25
