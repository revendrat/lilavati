"""Market risk: value at risk, expected shortfall, Monte Carlo option prices and Basel backtesting zones.

Conventions (read these before comparing with another system):

- Inputs are profit and loss (P&L) in currency units, positive for a gain. The loss is L = -P&L, and VaR
  and ES are reported as losses (positive numbers for a loss), at confidence ``alpha`` (0.99 = 99%).
- **VaR** at level alpha is the alpha-quantile of the loss: the smallest l with P(L <= l) >= alpha. For a
  sample this is the inverse of the empirical distribution function (Hyndman and Fan's definition 1,
  NumPy's ``method="inverted_cdf"``): the k-th smallest loss with k = ceil(n * alpha), computed in exact
  arithmetic so that n * alpha is not rounded across an integer.
- **ES** at level alpha is the average of the loss quantiles above alpha,
  ES = 1 / (1 - alpha) * integral from alpha to 1 of VaR_u du (Acerbi and Tasche, 2002). For a sample it
  is computed in closed form from the sorted losses, splitting the order statistic that straddles alpha,
  so ES is coherent also when losses tie or n * (1 - alpha) is not an integer. ES >= VaR.
- **Normal** VaR and ES take the P&L's mean and standard deviation over the horizon: VaR = -mu + sigma z,
  ES = -mu + sigma phi(z) / (1 - alpha), z the standard normal alpha-quantile. Scaling a one-day sigma to
  a longer horizon by the square root of time assumes independent, identically distributed returns; it
  is the caller's choice, not done here.
- **Lognormal position**: value V0 exp(X) after the horizon, X ~ N((mu - sigma^2/2) h, sigma^2 h), with mu
  and sigma annual and h in years; closed-form VaR and ES, and a Monte Carlo estimate to check against.
- **Monte Carlo** European option prices under Black-Scholes dynamics (no dividends), with antithetic
  variates and the discounted terminal price as a control variate (Glasserman, 2003, ch. 4); the result
  carries its standard error and a 95% interval. Seeded: the same seed gives the same estimate.
- **Basel traffic light** (Basel Committee, 1996, Table 2): with x exceptions in n days at coverage p, the
  cumulative probability P(X <= x), X ~ Binomial(n, 1 - p), is computed exactly; the yellow zone starts
  where it is at least 95%, the red zone where it is at least 99.99%. The plus factors are the table's and
  are given only for n = 250 and p = 0.99, the sample the table was set for.

References: Acerbi, C. and Tasche, D. (2002), On the coherence of expected shortfall, Journal of Banking &
Finance 26(7), 1487-1503, doi:10.1016/S0378-4266(02)00283-2. Glasserman, P. (2003), Monte Carlo Methods in
Financial Engineering, Springer, doi:10.1007/978-0-387-21617-1. Basel Committee on Banking Supervision
(1996), Supervisory framework for the use of "backtesting" in conjunction with the internal models
approach to market risk capital requirements, January 1996. Checks: docs/validation/risk.md.
"""

from __future__ import annotations

import math
from fractions import Fraction
from typing import Literal

import numpy as np
from pydantic import BaseModel, Field
from scipy.stats import norm

from lilavati.core.derivatives import DerivativesEngine

Zone = Literal["green", "yellow", "red"]

# Basel Committee (1996), Table 2: increase in the scaling factor by number of exceptions (250 days, 99%).
BASEL_PLUS_FACTOR_250: dict[int, float] = {0: 0.0, 1: 0.0, 2: 0.0, 3: 0.0, 4: 0.0, 5: 0.40, 6: 0.50,
                                           7: 0.65, 8: 0.75, 9: 0.85}
BASEL_RED_PLUS_FACTOR = 1.00


class VaRResult(BaseModel):
    method: Literal["historical", "normal", "lognormal", "monte carlo lognormal"]
    alpha: float = Field(description="confidence level, e.g. 0.99")
    var: float = Field(description="value at risk, a loss (positive for a loss), in P&L units")
    es: float = Field(description="expected shortfall, a loss, in P&L units; es >= var")
    n: int | None = Field(default=None, description="observations or simulated paths")
    standard_error_es: float | None = Field(default=None, description="Monte Carlo only: of the ES estimate")


class MonteCarloPrice(BaseModel):
    price: float
    standard_error: float
    ci_low: float = Field(description="95% interval: price - 1.96 standard errors")
    ci_high: float
    n_paths: int
    antithetic: bool
    control_variate: bool
    control_beta: float | None = Field(default=None, description="estimated control-variate coefficient")


class TrafficLight(BaseModel):
    exceptions: int
    n: int
    coverage: float
    cumulative_probability: float = Field(description="P(X <= exceptions) under the stated coverage")
    zone: Zone
    plus_factor: float | None = Field(description="Table 2 increase in the multiplication factor; only "
                                      "for n = 250 and coverage 0.99")


def _alpha(alpha: float) -> Fraction:
    if isinstance(alpha, bool) or not isinstance(alpha, (int, float)) or not math.isfinite(alpha) or not 0 < alpha < 1:
        raise ValueError(f"alpha must be a confidence level strictly between 0 and 1, got {alpha!r}")
    return Fraction(repr(float(alpha)))  # 0.99 as typed, not its binary neighbour


def _finite_array(values: object, name: str) -> np.ndarray:
    arr = np.asarray(values, dtype=float)
    if arr.ndim != 1 or arr.size == 0:
        raise ValueError(f"{name} must be a non-empty one-dimensional sequence")
    if not np.all(np.isfinite(arr)):
        raise ValueError(f"{name} contains NaN or infinite values")
    return arr


def historical_var_es(pnl: object, alpha: float = 0.99) -> VaRResult:
    """Historical VaR and ES of a P&L sample (gains positive). See the module docstring for definitions."""
    a = _alpha(alpha)
    losses = np.sort(-_finite_array(pnl, "pnl"))
    n = losses.size
    k = math.ceil(a * n)  # exact: the k-th smallest loss is the alpha-quantile
    var = float(losses[k - 1])
    # ES: the empirical quantile function is losses[i] on (i/n, (i+1)/n]; integrate it over (alpha, 1].
    first = Fraction(k, n) - a  # length of the straddling interval above alpha
    tail = float(first) * float(losses[k - 1]) + float(losses[k:].sum()) / n
    es = tail / float(1 - a)
    return VaRResult(method="historical", alpha=alpha, var=var, es=es, n=n)


def normal_var_es(mean: float, std: float, alpha: float = 0.99) -> VaRResult:
    """VaR and ES of P&L ~ Normal(mean, std) over the horizon (gains positive)."""
    _alpha(alpha)
    if not (math.isfinite(mean) and math.isfinite(std)) or std < 0:
        raise ValueError(f"mean must be finite and std finite and non-negative, got {mean!r}, {std!r}")
    z = float(norm.ppf(alpha))
    return VaRResult(method="normal", alpha=alpha, var=-mean + std * z,
                     es=-mean + std * float(norm.pdf(z)) / (1 - alpha))


def _lognormal_params(mu: float, sigma: float, horizon_years: float) -> tuple[float, float]:
    for name, v in (("mu", mu), ("sigma", sigma), ("horizon_years", horizon_years)):
        if not math.isfinite(v):
            raise ValueError(f"{name} must be finite, got {v!r}")
    if sigma <= 0 or horizon_years <= 0:
        raise ValueError("sigma and horizon_years must be positive")
    return (mu - 0.5 * sigma**2) * horizon_years, sigma * math.sqrt(horizon_years)


def lognormal_var_es(position_value: float, mu: float, sigma: float, horizon_years: float,
                     alpha: float = 0.99) -> VaRResult:
    """Closed-form VaR and ES of a long position worth V0 exp(X), X ~ N((mu - sigma^2/2) h, sigma^2 h).

    The loss V0 (1 - exp(X)) is decreasing in X, so VaR = V0 (1 - exp(m - s z)) and
    ES = V0 (1 - exp(m + s^2/2) Phi(-z - s) / (1 - alpha)), z the standard normal alpha-quantile."""
    _alpha(alpha)
    if not math.isfinite(position_value) or position_value <= 0:
        raise ValueError(f"position_value must be positive and finite, got {position_value!r}")
    m, s = _lognormal_params(mu, sigma, horizon_years)
    z = float(norm.ppf(alpha))
    var = -position_value * math.expm1(m - s * z)
    es = position_value * (1 - math.exp(m + 0.5 * s * s) * float(norm.cdf(-z - s)) / (1 - alpha))
    return VaRResult(method="lognormal", alpha=alpha, var=var, es=es)


def monte_carlo_lognormal_var_es(position_value: float, mu: float, sigma: float, horizon_years: float,
                                 alpha: float = 0.99, n_paths: int = 100_000, seed: int = 0) -> VaRResult:
    """Monte Carlo VaR and ES of the lognormal position of `lognormal_var_es`, with the historical
    estimator on simulated P&L. Seeded; the standard error of ES is from the tail sample."""
    _alpha(alpha)
    if n_paths < 100:
        raise ValueError("n_paths must be at least 100")
    m, s = _lognormal_params(mu, sigma, horizon_years)
    z = np.random.default_rng(seed).standard_normal(n_paths)
    pnl = position_value * np.expm1(m + s * z)
    hist = historical_var_es(pnl, alpha)
    tail = np.sort(-pnl)[math.ceil(_alpha(alpha) * n_paths) - 1:]
    se = float(np.std(tail, ddof=1) / math.sqrt(tail.size)) if tail.size > 1 else None
    return VaRResult(method="monte carlo lognormal", alpha=alpha, var=hist.var, es=hist.es, n=n_paths,
                     standard_error_es=se)


def monte_carlo_european_option(spot: float, strike: float, time_to_maturity: float, risk_free_rate: float,
                                volatility: float, is_call: bool = True, n_paths: int = 100_000, seed: int = 0,
                                antithetic: bool = True, control_variate: bool = True) -> MonteCarloPrice:
    """Monte Carlo price of a European option under Black-Scholes dynamics (no dividends).

    Rates and volatility are annual decimals, time in years. With ``antithetic`` each normal draw is paired
    with its negative and the pair averaged (``n_paths`` draws, n_paths/2 pairs). With ``control_variate``
    the discounted terminal price, whose expectation is the spot, is the control; its coefficient is
    estimated from the same sample. The standard error is that of the mean of the independent units."""
    for name, v in (("spot", spot), ("strike", strike), ("time_to_maturity", time_to_maturity),
                    ("volatility", volatility)):
        if not math.isfinite(v) or v <= 0:
            raise ValueError(f"{name} must be positive and finite, got {v!r}")
    if not math.isfinite(risk_free_rate):
        raise ValueError("risk_free_rate must be finite")
    if n_paths < 100 or (antithetic and n_paths % 2):
        raise ValueError("n_paths must be at least 100, and even with antithetic variates")
    rng = np.random.default_rng(seed)
    z = rng.standard_normal(n_paths // 2 if antithetic else n_paths)
    drift = (risk_free_rate - 0.5 * volatility**2) * time_to_maturity
    vol = volatility * math.sqrt(time_to_maturity)
    disc = math.exp(-risk_free_rate * time_to_maturity)

    def payoff_and_control(draws: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        st = spot * np.exp(drift + vol * draws)
        pay = np.maximum(st - strike, 0.0) if is_call else np.maximum(strike - st, 0.0)
        return disc * pay, disc * st

    y, c = payoff_and_control(z)
    if antithetic:
        y2, c2 = payoff_and_control(-z)
        y, c = 0.5 * (y + y2), 0.5 * (c + c2)
    beta: float | None = None
    if control_variate:
        cov = np.cov(y, c, ddof=1)
        beta = float(cov[0, 1] / cov[1, 1]) if cov[1, 1] > 0 else 0.0
        y = y - beta * (c - spot)
    price = float(y.mean())
    se = float(y.std(ddof=1) / math.sqrt(y.size))
    return MonteCarloPrice(price=price, standard_error=se, ci_low=price - 1.96 * se, ci_high=price + 1.96 * se,
                           n_paths=n_paths, antithetic=antithetic, control_variate=control_variate,
                           control_beta=beta)


def black_scholes_reference(spot: float, strike: float, time_to_maturity: float, risk_free_rate: float,
                            volatility: float, is_call: bool = True) -> float:
    """The closed-form price the Monte Carlo estimate should approach (`DerivativesEngine`)."""
    return float(DerivativesEngine.price_european_option(
        spot=spot, strike=strike, time_to_maturity=time_to_maturity, risk_free_rate=risk_free_rate,
        volatility=volatility, is_call=is_call).price)


def _binomial_cdf_exact(x: int, n: int, p: Fraction) -> Fraction:
    q = 1 - p
    return sum((Fraction(math.comb(n, k)) * p**k * q ** (n - k) for k in range(x + 1)), Fraction(0))


def basel_traffic_light(exceptions: int, n: int = 250, coverage: float = 0.99) -> TrafficLight:
    """Zone of a VaR backtest with `exceptions` days whose loss exceeded VaR, out of `n` days."""
    if isinstance(exceptions, bool) or not isinstance(exceptions, int) or exceptions < 0:
        raise ValueError(f"exceptions must be a non-negative integer, got {exceptions!r}")
    if isinstance(n, bool) or not isinstance(n, int) or n < 1 or exceptions > n:
        raise ValueError(f"n must be a positive integer of at least `exceptions`, got {n!r}")
    p = 1 - _alpha(coverage)
    cumulative = _binomial_cdf_exact(exceptions, n, p)
    zone: Zone = "red" if cumulative >= Fraction(9999, 10000) else "yellow" if cumulative >= Fraction(95, 100) else "green"
    plus: float | None = None
    if n == 250 and _alpha(coverage) == Fraction(99, 100):
        plus = BASEL_RED_PLUS_FACTOR if exceptions >= 10 else BASEL_PLUS_FACTOR_250[exceptions]
    return TrafficLight(exceptions=exceptions, n=n, coverage=coverage, cumulative_probability=float(cumulative),
                        zone=zone, plus_factor=plus)


def count_exceptions(pnl: object, var: object) -> int:
    """Days on which the loss exceeded that day's VaR (both sequences of equal length; VaR as a loss)."""
    p = _finite_array(pnl, "pnl")
    v_in = np.asarray(var, dtype=float)
    v = np.full(p.size, float(v_in)) if v_in.ndim == 0 else _finite_array(v_in, "var")
    if not np.all(np.isfinite(v)):
        raise ValueError("var must be finite")
    if v.size != p.size:
        raise ValueError("pnl and var must have the same length")
    return int(np.sum(-p > v))
