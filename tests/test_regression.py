"""Input checks and result shape for core/regression.py (numbers are checked in tests/reference)."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from lilavati.core.regression import ols_regression, regression_diagnostics

Y = [1.0, 2.1, 2.9, 4.2, 4.8, 6.3, 6.9, 8.4]
X = [0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0]


@pytest.mark.parametrize("run", [ols_regression, lambda y, x: regression_diagnostics(y, x, serial_lags=1)])
def test_input_checks(run) -> None:
    for y, x, message in (
        (Y[:-1], {"x": X}, "differ in length"),
        ([*Y[:-1], math.nan], {"x": X}, "y contains NaN"),
        (Y, {"x": [*X[:-1], math.inf]}, "'x' contains NaN or infinite"),
        (Y, {"x": [3.0] * 8}, "'x' is constant"),
        ([2.0] * 8, {"x": X}, "y is constant"),
        (Y, {}, "at least one regressor"),
        (Y, {"const": X}, "distinct"),
        (Y, {"x": X, "twice": [2 * v for v in X]}, "collinear"),
        (Y, {"x": np.ones((8, 2))}, "one-dimensional"),
        (Y[:2], {"x": X[:2]}, "more observations than coefficients"),
        ([1 + 2 * v for v in X], {"x": X}, "fit y exactly"),
    ):
        with pytest.raises(ValueError, match=message):
            run(y, x)


def test_hac_lags_are_required_for_hac_and_refused_otherwise() -> None:
    with pytest.raises(ValueError, match="needs hac_lags"):
        ols_regression(Y, {"x": X}, cov_type="HAC")
    with pytest.raises(ValueError, match="applies to cov_type 'HAC' only"):
        ols_regression(Y, {"x": X}, hac_lags=2)
    for bad in (-1, 8, 1.5, True):
        with pytest.raises(ValueError, match="hac_lags must"):
            ols_regression(Y, {"x": X}, cov_type="HAC", hac_lags=bad)
    with pytest.raises(ValueError, match="cov_type must be one of"):
        ols_regression(Y, {"x": X}, cov_type="HC4")
    for bad in (0, 6, 1.0, True):
        with pytest.raises(ValueError, match="serial_lags must"):
            regression_diagnostics(Y, {"x": X}, serial_lags=bad)
    for level in (0.0, 1.0, math.nan):
        with pytest.raises(ValueError, match="confidence"):
            ols_regression(Y, {"x": X}, confidence=level)


@pytest.mark.parametrize("cov_type", ["HC0", "HC1", "HC2", "HC3", "HAC"])
def test_an_observation_fitted_alone_is_refused_by_robust_errors(cov_type) -> None:
    # The leverage of the last observation is 1, computed as 1 - 1e-16: HC3 returned a rounding-error result.
    only_last = {"x": X, "last": [0.0] * 7 + [1.0]}
    with pytest.raises(ValueError, match="observation 7 .* fitted exactly"):
        ols_regression(Y, only_last, cov_type=cov_type, hac_lags=1 if cov_type == "HAC" else None)
    with_dummy = ols_regression(Y, only_last, cov_type="nonrobust")
    without = ols_regression(Y[:-1], {"x": X[:-1]}, cov_type="nonrobust")
    assert with_dummy.coefficients["x"] == pytest.approx(without.coefficients["x"], rel=1e-12)


def test_result_fields_and_data_frame_columns() -> None:
    frame = pd.DataFrame({"x": X, "z": [1.0, 0.0, 2.0, 1.0, 0.0, 1.0, 3.0, 1.0]})
    r = ols_regression(Y, dict(frame[["x", "z"]]), cov_type="HAC", hac_lags=2, confidence=0.9)
    assert r.names == ["const", "x", "z"] and r.df_resid == 5 and r.hac_lags == 2
    for values in (r.coefficients, r.standard_errors, r.t_statistics, r.p_values, r.confidence_intervals):
        assert list(values) == r.names
    assert any("up to 2 lag(s)" in text for text in r.assumptions)
    assert ols_regression(Y, {"x": X}).hac_lags is None


def test_units_scale_the_coefficients_only() -> None:
    small = ols_regression(Y, {"x": X}, cov_type="HAC", hac_lags=1)
    large = ols_regression(Y, {"x": [v * 1e12 for v in X]}, cov_type="HAC", hac_lags=1)
    assert large.coefficients["x"] * 1e12 == pytest.approx(small.coefficients["x"], rel=1e-12)
    assert large.t_statistics["x"] == pytest.approx(small.t_statistics["x"], rel=1e-10)


def test_one_regressor_has_an_inflation_factor_of_one() -> None:
    assert regression_diagnostics(Y, {"x": X}, serial_lags=1).variance_inflation_factors == {"x": 1.0}
