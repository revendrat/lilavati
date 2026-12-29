"""Ordinary least squares with robust standard errors, and the diagnostics that say when they are needed.

- ``ols_regression``: y = a + b_1 x_1 + ... + e by OLS, with classical, heteroskedasticity-consistent
  (HC0 to HC3) or Newey-West (HAC) standard errors, reported with the assumptions the choice needs.
- ``regression_diagnostics``: Durbin-Watson, Breusch-Godfrey (serial correlation), Breusch-Pagan in Koenker's
  form (heteroskedasticity) and variance inflation factors (collinearity), as raw statistics and p-values.

Conventions (read these before comparing with another system):

- A constant is always included and named ``const``. Observations are in time order, equally spaced, for HAC
  standard errors, Durbin-Watson and Breusch-Godfrey; the other results do not depend on the order.
- Coefficients are in units of y per unit of the regressor; nothing is standardised.
- HC1 is HC0 x n / (n - k), with k coefficients including the constant (Stata's ``vce(robust)``); HC2 and HC3
  divide each squared residual by (1 - h) and (1 - h)^2, h the leverage.
- HAC is Newey and West's estimator with Bartlett weights 1 - l / (L + 1) for lags l = 1..L, times
  n / (n - k): the formula Stata documents for ``newey``. statsmodels leaves the factor out by default
  (``use_correction=False``), so its default standard errors are smaller by the square root of (n - k) / n.
  With ``hac_lags=0`` HAC equals HC1. The number of lags is required, never chosen silently: autocorrelation
  beyond it is assumed to be zero. h-period overlapping returns overlap for h - 1 lags.
- t statistics are compared with the t distribution on n - k degrees of freedom for every covariance type.
  For HC and HAC that is an approximation: they are large-sample results, and HAC standard errors are too
  small when the errors and regressors are persistent (measured in docs/validation/regression.md).
- Breusch-Godfrey is n R^2 of the residuals on the regressors and L lagged residuals, the missing first lags
  set to zero, against chi-squared(L). Breusch-Pagan is n R^2 of the squared residuals on the regressors
  (Koenker's studentised form, no normality assumption) against chi-squared(k - 1).
- Durbin-Watson is about 2 without first-order autocorrelation, towards 0 with positive and 4 with negative
  autocorrelation. It has no p-value here and is not valid when a regressor is a lag of y.

Not done: automatic lag choice, prewhitening, clustered or panel standard errors, weighted least squares, fixed-b
critical values. An observation that a regressor fits alone (a one-date dummy) is refused with
robust standard errors. Robust standard errors do not correct a biased coefficient (an omitted variable, a lagged y with
autocorrelated errors, a trend shared by two unrelated series).

References: StataCorp, Time Series Reference Manual, "newey", and Base Reference Manual, "regress postestimation
time series" and "regress postestimation" (methods and formulas, and the worked examples), read 2026-12-29. They
cite Newey and West (1987), Econometrica 55, 703-708; White (1980), Econometrica 48, 817-838; Breusch (1978);
Breusch and Pagan (1979); Koenker (1981); the originals were not read. Checks: docs/validation/regression.md.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any, Literal

import numpy as np
import statsmodels.api as sm
from pydantic import BaseModel, Field
from scipy import stats

CovType = Literal["nonrobust", "HC0", "HC1", "HC2", "HC3", "HAC"]
COV_TYPES: tuple[str, ...] = ("nonrobust", "HC0", "HC1", "HC2", "HC3", "HAC")
CONSTANT = "const"

_LINEAR = "The regressors are uncorrelated with the error (no omitted variable or reverse causality)."
_ASSUMPTIONS: dict[str, list[str]] = {
    "nonrobust": [_LINEAR, "The errors have constant variance and are not autocorrelated."],
    "HC": [_LINEAR, "The errors may have changing variance but are not autocorrelated.",
           "Large-sample result: the t distribution is an approximation."],
    "HAC": [_LINEAR, "The errors may have changing variance and be autocorrelated up to {lags} lag(s); "
                     "autocorrelation beyond that is taken as zero.",
            "The observations are in time order and equally spaced; the series are stationary.",
            "Large-sample result: with persistent series the standard errors are still too small."],
}


class RegressionResult(BaseModel):
    names: list[str] = Field(description="coefficient names, the constant first")
    n_obs: int
    df_resid: int = Field(description="n - k, with k coefficients including the constant")
    coefficients: dict[str, float]
    standard_errors: dict[str, float]
    t_statistics: dict[str, float]
    p_values: dict[str, float] = Field(description="two-sided, t distribution with n - k degrees of freedom")
    confidence: float
    confidence_intervals: dict[str, tuple[float, float]]
    r_squared: float
    adjusted_r_squared: float
    cov_type: str
    hac_lags: int | None = Field(description="Newey-West lags; None for the other covariance types")
    assumptions: list[str] = Field(description="what must hold for the standard errors to be valid")


class RegressionDiagnostics(BaseModel):
    n_obs: int
    durbin_watson: float = Field(description="about 2 without first-order autocorrelation; no p-value")
    breusch_godfrey: float = Field(description="n R^2; null: no autocorrelation up to serial_lags")
    breusch_godfrey_p_value: float = Field(description="chi-squared with serial_lags degrees of freedom")
    serial_lags: int
    breusch_pagan: float = Field(description="n R^2 (Koenker); null: constant error variance")
    breusch_pagan_p_value: float = Field(description="chi-squared with k - 1 degrees of freedom")
    variance_inflation_factors: dict[str, float] = Field(
        description="1 / (1 - R^2) of each regressor on the others and the constant; 1 with one regressor")


# --------------------------------------------------------------------------------------------- validation


def _whole(value: Any, name: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, np.integer)):
        raise ValueError(f"{name} must be a whole number; got {value!r}.")
    if not low <= value <= high:
        raise ValueError(f"{name} must lie between {low} and {high} for this sample; got {value}.")
    return int(value)


def _vector(values: Sequence[float] | np.ndarray, name: str) -> np.ndarray:
    data = np.asarray(values, dtype=np.float64)
    if data.ndim != 1:
        raise ValueError(f"{name} must be one-dimensional; got shape {data.shape}.")
    if not np.all(np.isfinite(data)):
        raise ValueError(f"{name} contains NaN or infinite values.")
    if data.size and np.ptp(data) == 0.0:
        raise ValueError(f"{name} is constant.")
    return data


def _design(y: Sequence[float] | np.ndarray,
            regressors: Mapping[str, Sequence[float] | np.ndarray]) -> tuple[np.ndarray, np.ndarray, list[str]]:
    """The dependent variable, the design matrix (constant first) and the coefficient names."""
    target = _vector(y, "y")
    if not regressors:
        raise ValueError("at least one regressor is needed.")
    names = [CONSTANT, *(str(name) for name in regressors)]
    if len(set(names)) != len(names):
        raise ValueError(f"regressor names must be distinct and not {CONSTANT!r} (added automatically).")
    columns = [np.ones_like(target)]
    for name, values in regressors.items():
        column = _vector(values, f"regressor {name!r}")
        if column.size != target.size:
            raise ValueError(f"y and regressor {name!r} differ in length ({target.size} and {column.size}).")
        columns.append(column)
    if target.size <= len(names):
        raise ValueError(f"need more observations than coefficients; got {target.size} for {len(names)}.")
    return target, np.column_stack(columns), names


def _scaled(design: np.ndarray, names: list[str]) -> tuple[np.ndarray, np.ndarray]:
    """The design with every column at unit length, and the lengths: a regressor in billions next to one in
    decimals is not mistaken for a collinear one. The rank is checked on the scaled columns."""
    lengths = np.max(np.abs(design), axis=0)
    unit = design / lengths
    norms = np.linalg.norm(unit, axis=0)
    unit = unit / norms
    if np.linalg.matrix_rank(unit) < design.shape[1]:
        raise ValueError(f"the regressors are collinear with each other or the constant ({', '.join(names[1:])}): "
                         "the coefficients are not identified.")
    return unit, lengths * norms


# --------------------------------------------------------------------------------------------- estimation


def fit_ols(y: np.ndarray, design: np.ndarray, cov_type: str, hac_lags: int | None = None) -> Any:
    """statsmodels' OLS fit with the covariance conventions of this module (t distribution, the n / (n - k)
    factor for HAC). ``y`` and ``design`` must already be validated and of full column rank."""
    if cov_type not in COV_TYPES:
        raise ValueError(f"cov_type must be one of {COV_TYPES}; got {cov_type!r}.")
    if cov_type != "nonrobust":
        q = np.linalg.qr(design)[0]
        alone = np.flatnonzero(1.0 - np.sum(q * q, axis=1) < 1e-10)
        if alone.size:
            raise ValueError(f"observation {int(alone[0])} (counted from 0) is fitted exactly by its own regressor, "
                             f"such as a dummy for one date: its residual is zero, so {cov_type} standard errors are "
                             "undefined or far too small. Drop it (the other coefficients do not change) or use "
                             "'nonrobust'.")
    if cov_type != "HAC":
        if hac_lags is not None:
            raise ValueError(f"hac_lags applies to cov_type 'HAC' only; got cov_type {cov_type!r}.")
        fit = sm.OLS(y, design).fit(cov_type=cov_type, use_t=True)
    else:
        if hac_lags is None:
            raise ValueError("cov_type 'HAC' needs hac_lags, the number of lags at which errors may be correlated "
                             "(for example h - 1 for h-period overlapping returns).")
        lags = _whole(hac_lags, "hac_lags", 0, y.size - 1)
        fit = sm.OLS(y, design).fit(cov_type="HAC", use_t=True,
                                    cov_kwds={"maxlags": lags, "use_correction": True})
    if int(round(fit.df_resid)) != y.size - design.shape[1]:  # statsmodels must not have dropped a column
        raise RuntimeError(f"unexpected residual degrees of freedom {fit.df_resid} for {y.size} observations.")
    return fit


def _checked_residuals(y: np.ndarray, resid: np.ndarray) -> None:
    if np.linalg.norm(resid) <= 1e-12 * np.linalg.norm(y):
        raise ValueError("the regressors fit y exactly: the residuals are rounding error, so standard errors and "
                         "diagnostics are undefined (is y computed from the regressors?).")


def ols_regression(y: Sequence[float] | np.ndarray, regressors: Mapping[str, Sequence[float] | np.ndarray],
                   *, cov_type: CovType = "HC1", hac_lags: int | None = None,
                   confidence: float = 0.95) -> RegressionResult:
    """Regress y on a constant and the named regressors by OLS.

    ``regressors`` maps names to series (a pandas DataFrame's columns work: ``dict(df[["x1", "x2"]])``).
    ``cov_type`` picks the standard errors: "nonrobust", "HC0" to "HC3", or "HAC" (Newey-West), which needs
    ``hac_lags`` and observations in time order. The coefficients are the same for every choice. The result's
    ``assumptions`` say what must hold for the standard errors.
    """
    level = float(confidence)
    if not (math.isfinite(level) and 0.0 < level < 1.0):
        raise ValueError(f"confidence must lie strictly between 0 and 1; got {confidence!r}.")
    target, design, names = _design(y, regressors)
    unit, lengths = _scaled(design, names)
    fit = fit_ols(target, unit, cov_type, hac_lags)
    _checked_residuals(target, fit.resid)
    errors = np.asarray(fit.bse) / lengths
    if not np.all(np.isfinite(errors)) or np.any(errors <= 0.0):
        raise ValueError(f"the {cov_type} standard errors are not positive and finite for this sample.")
    params = np.asarray(fit.params) / lengths
    tvals = params / errors
    df = target.size - len(names)
    half = float(stats.t.isf((1.0 - level) / 2.0, df)) * errors
    kind = "HC" if cov_type.startswith("HC") else cov_type

    def named(values: np.ndarray) -> dict[str, float]:
        return {name: float(v) for name, v in zip(names, values, strict=True)}

    return RegressionResult(
        names=names,
        n_obs=int(target.size),
        df_resid=df,
        coefficients=named(params),
        standard_errors=named(errors),
        t_statistics=named(tvals),
        p_values=named(2.0 * stats.t.sf(np.abs(tvals), df)),
        confidence=level,
        confidence_intervals={n: (float(b - h), float(b + h)) for n, b, h in zip(names, params, half, strict=True)},
        r_squared=float(fit.rsquared),
        adjusted_r_squared=float(fit.rsquared_adj),
        cov_type=cov_type,
        hac_lags=int(hac_lags) if hac_lags is not None else None,
        assumptions=[text.format(lags=hac_lags) for text in _ASSUMPTIONS[kind]],
    )


# --------------------------------------------------------------------------------------------- diagnostics


def _n_r_squared(target: np.ndarray, design: np.ndarray) -> float:
    """n times the centred R^2 of an auxiliary regression with a constant."""
    fitted = design @ np.linalg.lstsq(design, target, rcond=None)[0]
    centred = target - target.mean()
    return float(target.size * (1.0 - np.sum((target - fitted) ** 2) / np.sum(centred ** 2)))


def regression_diagnostics(y: Sequence[float] | np.ndarray,
                           regressors: Mapping[str, Sequence[float] | np.ndarray],
                           *, serial_lags: int) -> RegressionDiagnostics:
    """Diagnostics of the OLS regression of y on a constant and the named regressors.

    ``serial_lags`` is the highest order of autocorrelation Breusch-Godfrey tests for (1 for first order, 12 for
    a year of monthly data). A small p-value rejects "no autocorrelation" or "constant variance"; a large one does
    not show that they hold. Breusch-Godfrey itself assumes constant variance.
    """
    target, design, names = _design(y, regressors)
    unit, _ = _scaled(design, names)
    n, k = unit.shape
    lags = _whole(serial_lags, "serial_lags", 1, max(n - k - 1, 0))
    resid = np.asarray(sm.OLS(target, unit).fit().resid)
    _checked_residuals(target, resid)
    resid = resid / np.linalg.norm(resid)
    lagged = np.column_stack([np.concatenate([np.zeros(lag), resid[:-lag]]) for lag in range(1, lags + 1)])
    serial = _n_r_squared(resid, np.column_stack([unit, lagged]))
    squared = resid ** 2
    if np.ptp(squared) <= 1e-12 * np.max(squared):
        raise ValueError("every squared residual is the same, so the Breusch-Pagan statistic is undefined.")
    hetero = _n_r_squared(squared, unit)
    inflation = {}
    for j in range(1, k):
        others = np.delete(unit, j, axis=1)
        gap = 1.0 - _n_r_squared(unit[:, j], others) / n if k > 2 else 1.0
        inflation[names[j]] = float(1.0 / gap)
    return RegressionDiagnostics(
        n_obs=n,
        durbin_watson=float(np.sum(np.diff(resid) ** 2)),
        breusch_godfrey=serial,
        breusch_godfrey_p_value=float(stats.chi2.sf(serial, lags)),
        serial_lags=lags,
        breusch_pagan=hetero,
        breusch_pagan_p_value=float(stats.chi2.sf(hetero, k - 1)),
        variance_inflation_factors=inflation,
    )
