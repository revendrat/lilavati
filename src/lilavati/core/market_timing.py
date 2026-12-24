"""Market-timing tests of a fund's returns: Treynor-Mazuy and Henriksson-Merton.

Three tests of whether a manager moved the portfolio's market exposure ahead of the market:

- ``treynor_mazuy_regression``: the excess return of the portfolio regressed on the market's excess return
  and its square, r_p = alpha + beta x + gamma x^2 + e (Treynor and Mazuy, 1966, who "add a quadratic term"
  to the market-model regression, as Henriksson and Merton (1981, p. 4) describe it). gamma > 0 indicates
  timing: the portfolio's beta rises with the market's return.
- ``henriksson_merton_regression``: equation (18) of Henriksson and Merton (1981),
  r_p = alpha + beta_1 x + beta_2 y + e with y = max(0, -x), the payoff of a put on the market struck at the
  riskless return. For a manager who holds beta eta_1 after forecasting a down market and eta_2 after an up
  forecast, correct with conditional probabilities p_1 (down) and p_2 (up), the large-sample limits are
  beta_1 = p_2 eta_2 + (1 - p_2) eta_1 (the up-market beta), beta_2 = (p_1 + p_2 - 1)(eta_2 - eta_1) (the
  timing coefficient; zero without skill or without acting on it) and alpha = the selectivity return lambda
  (equations 22-24). The down-market beta is beta_1 - beta_2 (the paper's equivalent form with
  min(0, x) and max(0, x), equations 25-26).
- ``henriksson_merton_test``: the nonparametric test of section II for observed forecasts. With N_1 down
  markets (x <= 0), N_2 up markets, n down forecasts of which n_1 were right, the number of correct down
  forecasts is hypergeometric under no skill (p_1 + p_2 = 1), whatever the return distribution
  (equation 6). The p-values come from that hypergeometric distribution (SciPy), not from the paper's
  normal approximation; ``henriksson_merton_critical_values`` gives the critical numbers of correct
  forecasts in exact integer arithmetic.

Conventions (read these before comparing with another system):

- Returns are per-period decimals in excess of the riskless rate, both portfolio and market, aligned period by
  period; alpha is per period, not annualised. Returns should be gross of management fees: a fee charged as
  a fixed fraction m of assets lowers alpha by m (the paper's footnote 9).
- A down market is x <= 0 and an up market x > 0, as in the paper (Z_M <= R and Z_M > R).
- Forecasts are 1 for "the market will beat the riskless asset" and 0 otherwise.
- Regression standard errors are statsmodels' OLS with the chosen covariance: "nonrobust", or the
  heteroskedasticity-consistent "HC0" (White, 1980), "HC1" (HC0 x n / (n - 3), the default), "HC2" or "HC3"
  (as statsmodels defines them). The timing regressions are heteroskedastic by construction (the paper's
  footnote 10: the error's spread grows with |x|), so the default is robust. p-values use the t distribution
  with n - 3 degrees of freedom for every covariance type. No autocorrelation-robust (HAC) option yet.
- The one-sided p-value is for timing > 0, the alternative the papers argue for (a rational forecaster is
  not systematically wrong); the two-sided p-value is also reported.

Not done: the unconditional hit-rate (binomial) test of equation (11), which Henriksson and Merton show also
rejects a "stopped clock" that always forecasts up when up markets were frequent; multi-factor benchmarks;
conditional (time-varying beta) versions; HAC standard errors.

References: Henriksson, R. D. and Merton, R. C. (1981), "On market timing and investment performance part II:
statistical procedures for evaluating forecasting skills", MIT Sloan School working paper 1202-81 (the version
read); published in the Journal of Business 54(4), 513-533. Treynor, J. and Mazuy, F. (1966), "Can mutual funds
outguess the market?", Harvard Business Review 44 (July-August), 131-136, as Henriksson and Merton cite it (not
read: the specification is taken from their description). Checks: docs/validation/market_timing.md.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from decimal import Decimal
from fractions import Fraction
from typing import Literal

import numpy as np
import statsmodels.api as sm
from pydantic import BaseModel, Field
from scipy import stats

CovType = Literal["nonrobust", "HC0", "HC1", "HC2", "HC3"]
_COV_TYPES: tuple[str, ...] = ("nonrobust", "HC0", "HC1", "HC2", "HC3")
_MIN_OBS = 6  # three coefficients and at least three residual degrees of freedom
#: Largest design for which ``henriksson_merton_critical_values`` sums the exact tails.
MAX_EXACT_OBS = 5000


class TimingRegression(BaseModel):
    model: Literal["treynor_mazuy", "henriksson_merton"]
    n_obs: int
    alpha: float = Field(description="per-period excess return not explained by the market terms, decimal")
    beta: float = Field(description="Treynor-Mazuy: beta at a zero market excess return; Henriksson-Merton: "
                                    "the up-market beta beta_1")
    timing: float = Field(description="Treynor-Mazuy gamma (per unit of x squared) or Henriksson-Merton beta_2")
    down_market_beta: float | None = Field(default=None, description="Henriksson-Merton only: beta_1 - beta_2")
    standard_errors: dict[str, float] = Field(description="keys alpha, beta, timing")
    t_statistics: dict[str, float]
    p_values: dict[str, float] = Field(description="two-sided, t distribution with n - 3 degrees of freedom")
    timing_p_value_one_sided: float = Field(description="p-value for the alternative timing > 0")
    r_squared: float
    cov_type: str


class TimingForecastTest(BaseModel):
    n_obs: int = Field(description="N, periods")
    down_markets: int = Field(description="N_1, periods with market excess return <= 0")
    up_markets: int = Field(description="N_2, periods with market excess return > 0")
    forecasts_down: int = Field(description="n, periods forecast as down")
    correct_down: int = Field(description="n_1, down forecasts in down markets")
    incorrect_up: int = Field(description="n_2, down forecasts in up markets")
    p1: float = Field(description="n_1 / N_1, the share of down markets forecast correctly")
    p2: float = Field(description="1 - n_2 / N_2, the share of up markets forecast correctly")
    p1_plus_p2: float = Field(description="1 without skill, above 1 with skill (Henriksson-Merton)")
    expected_correct_down: float = Field(description="n N_1 / N, the mean of n_1 under no skill (eq. 10a)")
    std_correct_down: float = Field(description="standard deviation of n_1 under no skill: the square root of "
                                                "n N_1 N_2 (N - n) / (N^2 (N - 1))")
    z_statistic: float | None = Field(description="(n_1 - mean) / std, no continuity correction; None when "
                                                  "the null distribution is a single point (n = 0 or n = N)")
    p_value_one_sided: float = Field(description="P(n_1 or more correct down forecasts | no skill), "
                                                   "hypergeometric")
    p_value_two_sided: float = Field(description="twice the smaller tail, capped at 1 (the paper's "
                                                 "equal-tail rule, eq. 8)")


class TimingCriticalValues(BaseModel):
    confidence: float
    one_tail: int | None = Field(description="x*: reject no skill when n_1 >= x*; None if no outcome can")
    two_tail_upper: int | None = Field(description="reject when n_1 >= this; None if unattainable")
    two_tail_lower: int | None = Field(description="reject when n_1 <= this; None if unattainable")


# --------------------------------------------------------------------------------------------- validation


def _series(values: Sequence[float] | np.ndarray, name: str) -> np.ndarray:
    data = np.asarray(values, dtype=np.float64)
    if data.ndim != 1:
        raise ValueError(f"{name} must be one-dimensional; got shape {data.shape}.")
    if not np.all(np.isfinite(data)):
        raise ValueError(f"{name} contains NaN or infinite values.")
    return data


def _paired(portfolio_excess: Sequence[float] | np.ndarray,
            market_excess: Sequence[float] | np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    rp = _series(portfolio_excess, "portfolio_excess")
    x = _series(market_excess, "market_excess")
    if rp.size != x.size:
        raise ValueError(f"portfolio_excess and market_excess differ in length ({rp.size} and {x.size}).")
    if rp.size < _MIN_OBS:
        raise ValueError(f"need at least {_MIN_OBS} periods for a three-coefficient regression; got {rp.size}.")
    return rp, x


def _exact_probability(value: float | Fraction, name: str) -> Fraction:
    """A probability in (0, 1) as an exact fraction: a float is read as the shortest decimal that prints the
    same (0.99 is 99/100), so a tail equal to 1 - confidence counts as not exceeding it."""
    if isinstance(value, Fraction):
        exact = value
    else:
        f = float(value)
        if not math.isfinite(f):
            raise ValueError(f"{name} must be finite; got {value!r}.")
        exact = Fraction(Decimal(repr(f)))
    if not 0 < exact < 1:
        raise ValueError(f"{name} must lie strictly between 0 and 1; got {value!r}.")
    return exact


# --------------------------------------------------------------------------------------------- regressions


def _fit(model: Literal["treynor_mazuy", "henriksson_merton"], rp: np.ndarray, x: np.ndarray,
         timing_regressor: np.ndarray, cov_type: str) -> TimingRegression:
    if cov_type not in _COV_TYPES:
        raise ValueError(f"cov_type must be one of {_COV_TYPES}; got {cov_type!r}.")
    design = np.column_stack([np.ones_like(x), x, timing_regressor])
    if np.linalg.matrix_rank(design) < 3:
        raise ValueError("the market terms are collinear (too few distinct market returns, or none on one side "
                         "of zero): the timing coefficient is not identified.")
    fit = sm.OLS(rp, design).fit(cov_type=cov_type, use_t=True)
    names = ("alpha", "beta", "timing")
    params = [float(v) for v in fit.params]
    se = [float(v) for v in fit.bse]
    tvals = [float(v) for v in fit.tvalues]
    pvals = [float(v) for v in fit.pvalues]
    df = int(round(fit.df_resid))
    if df != rp.size - 3:  # statsmodels must not have dropped a column
        raise RuntimeError(f"unexpected residual degrees of freedom {df} for {rp.size} observations.")
    return TimingRegression(
        model=model,
        n_obs=int(rp.size),
        alpha=params[0],
        beta=params[1],
        timing=params[2],
        down_market_beta=params[1] - params[2] if model == "henriksson_merton" else None,
        standard_errors=dict(zip(names, se, strict=True)),
        t_statistics=dict(zip(names, tvals, strict=True)),
        p_values=dict(zip(names, pvals, strict=True)),
        timing_p_value_one_sided=float(stats.t.sf(tvals[2], df)),
        r_squared=float(fit.rsquared),
        cov_type=cov_type,
    )


def treynor_mazuy_regression(portfolio_excess: Sequence[float] | np.ndarray,
                             market_excess: Sequence[float] | np.ndarray,
                             *, cov_type: CovType = "HC1") -> TimingRegression:
    """Fit r_p = alpha + beta x + gamma x^2 + e by OLS; ``timing`` is gamma.

    Inputs are per-period excess returns (decimals) of the portfolio and the market, aligned. A manager whose
    beta moves with a forecast of the market's return, beta(t) = b + theta (x + noise), has gamma = theta in
    large samples. gamma has units of 1 / return: scale it by the variance of x to compare funds.
    """
    rp, x = _paired(portfolio_excess, market_excess)
    return _fit("treynor_mazuy", rp, x, x * x, cov_type)


def henriksson_merton_regression(portfolio_excess: Sequence[float] | np.ndarray,
                                 market_excess: Sequence[float] | np.ndarray,
                                 *, cov_type: CovType = "HC1") -> TimingRegression:
    """Fit r_p = alpha + beta_1 x + beta_2 max(0, -x) + e by OLS (Henriksson and Merton 1981, eq. 18).

    ``beta`` is the up-market beta beta_1, ``timing`` is beta_2 (the number of free puts on the market the
    manager's forecasts provide, per unit of assets) and ``down_market_beta`` is beta_1 - beta_2. Inputs are
    per-period excess returns (decimals), aligned; both up (x > 0) and down (x <= 0) markets are required.
    """
    rp, x = _paired(portfolio_excess, market_excess)
    return _fit("henriksson_merton", rp, x, np.maximum(0.0, -x), cov_type)


# --------------------------------------------------------------------------------------------- nonparametric


def _tail_counts(n_obs: int, down: int, n: int) -> tuple[int, int, list[int]]:
    """Support bounds and the hypergeometric weights C(N_1, x) C(N_2, n - x) on them (integers)."""
    up = n_obs - down
    lo, hi = max(0, n - up), min(down, n)
    weights = [math.comb(down, k) * math.comb(up, n - k) for k in range(lo, hi + 1)]
    return lo, hi, weights


def henriksson_merton_test(forecasts: Sequence[int | bool] | np.ndarray,
                           market_excess: Sequence[float] | np.ndarray) -> TimingForecastTest:
    """Henriksson-Merton nonparametric test of observed market-timing forecasts.

    ``forecasts[t]`` is 1 (or True) if the forecast for period t, made before it, was that the market would
    beat the riskless asset, else 0; ``market_excess[t]`` is the period's market excess return (decimal).
    Raises if there is no up market or no down market (p_1 or p_2 undefined). Under no skill the result does
    not depend on how often the market rose, so a forecaster who always says "up" gets p_1 + p_2 = 1 and a
    one-sided p-value of 1 however many up markets there were.
    """
    x = _series(market_excess, "market_excess")
    raw = np.asarray(forecasts)
    if raw.ndim != 1:
        raise ValueError(f"forecasts must be one-dimensional; got shape {raw.shape}.")
    if raw.size != x.size:
        raise ValueError(f"forecasts and market_excess differ in length ({raw.size} and {x.size}).")
    values = []
    for i, f in enumerate(raw.tolist()):
        if isinstance(f, bool) or f in (0, 1):
            values.append(int(f))
        else:
            raise ValueError(f"forecasts[{i}] is {f!r}; forecasts must be 0 or 1 (1 = market beats riskless).")
    up_forecast = np.asarray(values, dtype=bool)
    down_market = x <= 0.0
    n_obs = int(x.size)
    down = int(down_market.sum())
    up = n_obs - down
    if down == 0 or up == 0:
        raise ValueError(f"need at least one down market (x <= 0) and one up market (x > 0); got {down} down and "
                         f"{up} up: p1 + p2 is undefined.")
    n = int((~up_forecast).sum())
    n1 = int((~up_forecast & down_market).sum())
    n2 = n - n1

    # SciPy's hypergeom(M, n, N): M items, n "successes", N drawn. Here the items are the periods, the
    # successes the down markets and the draws the down forecasts; n_1 is the number of successes drawn.
    dist = stats.hypergeom(n_obs, down, n)
    upper = float(dist.sf(n1 - 1))  # P(n_1 or more)
    lower = float(dist.cdf(n1))  # P(n_1 or fewer)
    mean = Fraction(n * down, n_obs)
    var = Fraction(n * down * up * (n_obs - n), n_obs * n_obs * (n_obs - 1))
    std = math.sqrt(var)
    return TimingForecastTest(
        n_obs=n_obs, down_markets=down, up_markets=up, forecasts_down=n, correct_down=n1, incorrect_up=n2,
        p1=n1 / down, p2=1 - n2 / up, p1_plus_p2=float(Fraction(n1, down) + 1 - Fraction(n2, up)),
        expected_correct_down=float(mean), std_correct_down=std,
        z_statistic=float((n1 - mean) / std) if var > 0 else None,
        p_value_one_sided=min(1.0, upper), p_value_two_sided=min(1.0, 2 * min(upper, lower)),
    )


def henriksson_merton_critical_values(n_obs: int, down_markets: int, forecasts_down: int,
                                      confidence: float | Fraction = 0.99) -> TimingCriticalValues:
    """Critical numbers of correct down forecasts n_1 for the test at a confidence level (eqs. 8-9).

    Following the paper's footnote 6, the one-tail value x* is the lowest x whose upper tail P(n_1 >= x) does
    not exceed 1 - confidence; the two-tail upper and lower values use (1 - confidence) / 2 in each tail (the
    highest x whose lower tail does not exceed it). Tails are compared exactly, in integer arithmetic, so
    designs are limited to ``MAX_EXACT_OBS`` periods (about a second at the limit); for longer samples use the
    p-value of ``henriksson_merton_test``. ``None`` means no outcome rejects at that level.
    """
    for value, name in ((n_obs, "n_obs"), (down_markets, "down_markets"), (forecasts_down, "forecasts_down")):
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"{name} must be an integer; got {value!r}.")
    if n_obs > MAX_EXACT_OBS:
        raise ValueError(f"exact critical values are limited to {MAX_EXACT_OBS} periods; got {n_obs}. Use the "
                         "p-value of henriksson_merton_test for longer samples.")
    if not 0 < down_markets < n_obs:
        raise ValueError(f"down_markets must lie strictly between 0 and n_obs={n_obs}; got {down_markets}.")
    if not 0 <= forecasts_down <= n_obs:
        raise ValueError(f"forecasts_down must lie in [0, n_obs={n_obs}]; got {forecasts_down}.")
    c = _exact_probability(confidence, "confidence")
    lo, hi, weights = _tail_counts(n_obs, down_markets, forecasts_down)
    total = math.comb(n_obs, forecasts_down)

    def lowest_upper(level: Fraction) -> int | None:
        tail = 0
        best = None
        for k in range(hi, lo - 1, -1):  # grow the upper tail from the top
            tail += weights[k - lo]
            if Fraction(tail, total) <= level:
                best = k
            else:
                break
        return best

    def highest_lower(level: Fraction) -> int | None:
        tail = 0
        best = None
        for k in range(lo, hi + 1):
            tail += weights[k - lo]
            if Fraction(tail, total) <= level:
                best = k
            else:
                break
        return best

    return TimingCriticalValues(confidence=float(c), one_tail=lowest_upper(1 - c),
                                two_tail_upper=lowest_upper((1 - c) / 2), two_tail_lower=highest_lower((1 - c) / 2))
