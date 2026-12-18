"""Market risk (`lilavati.core.risk`) against independent references.

- Basel traffic light: Basel Committee on Banking Supervision (1996), "Supervisory framework for the use
  of 'backtesting' in conjunction with the internal models approach to market risk capital
  requirements", Table 2 (zones, increase in the scaling factor, cumulative probability for 250
  observations at 99% coverage) and Table 1 (type 1 error column), values copied as printed.
- Historical VaR: NumPy's quantile with ``method="inverted_cdf"`` (Hyndman and Fan's definition 1).
- Historical ES: the definition ES = 1/(1 - alpha) * integral over (alpha, 1] of the empirical quantile
  function, integrated in exact rational arithmetic here, independently of the module's closed form.
- Normal and lognormal VaR and ES: SciPy's normal and lognormal quantile functions, and the ES integral
  evaluated numerically with ``scipy.integrate.quad``.
- Monte Carlo option prices: the Black-Scholes closed form (`DerivativesEngine`, checked against QuantLib
  in tests/reference/test_derivatives_reference.py); the 95% intervals must cover it at the nominal rate.

Run as a script to print the figures quoted on docs/validation/risk.md.
"""

from __future__ import annotations

import math
from fractions import Fraction

import numpy as np
import pytest
from scipy import integrate
from scipy.stats import lognorm, norm

from lilavati.core.risk import (
    basel_traffic_light,
    black_scholes_reference,
    count_exceptions,
    historical_var_es,
    lognormal_var_es,
    monte_carlo_european_option,
    monte_carlo_lognormal_var_es,
    normal_var_es,
)

# --- Basel Committee (1996) -------------------------------------------------------------------------
# Table 2, as printed: exceptions -> (zone, increase in scaling factor, cumulative probability in %).
TABLE_2 = {0: ("green", 0.00, 8.11), 1: ("green", 0.00, 28.58), 2: ("green", 0.00, 54.32),
           3: ("green", 0.00, 75.81), 4: ("green", 0.00, 89.22), 5: ("yellow", 0.40, 95.88),
           6: ("yellow", 0.50, 98.63), 7: ("yellow", 0.65, 99.60), 8: ("yellow", 0.75, 99.89),
           9: ("yellow", 0.85, 99.97), 10: ("red", 1.00, 99.99)}
# Table 1, "Model is accurate" (coverage 99%), type 1 column in %: P(X >= x), rejecting an accurate model.
TABLE_1_TYPE_1 = {0: 100.0, 1: 91.9, 2: 71.4, 3: 45.7, 4: 24.2, 5: 10.8, 6: 4.1, 7: 1.4, 8: 0.4, 9: 0.1, 10: 0.0}


@pytest.mark.parametrize("x", sorted(TABLE_2))
def test_basel_table_2(x: int) -> None:
    zone, plus, cum_pct = TABLE_2[x]
    t = basel_traffic_light(x)
    assert (t.zone, t.plus_factor) == (zone, plus)
    assert round(100 * t.cumulative_probability, 2) == cum_pct


@pytest.mark.parametrize("x", sorted(TABLE_1_TYPE_1))
def test_basel_table_1_type_1_errors(x: int) -> None:
    below = basel_traffic_light(x - 1).cumulative_probability if x > 0 else 0.0
    assert round(100 * (1 - below), 1) == TABLE_1_TYPE_1[x]


def test_basel_other_sample_sizes_follow_the_rule_and_have_no_table_plus_factor() -> None:
    # "For other sample sizes, the yellow zone begins at the point where the cumulative probability equals
    # or exceeds 95%, and the red zone ... 99.99%." The zones must be monotone and the boundaries exact.
    for n in (100, 500, 1000):
        zones = [basel_traffic_light(x, n).zone for x in range(0, 40)]
        assert zones == sorted(zones, key=["green", "yellow", "red"].index)
        assert all(basel_traffic_light(x, n).plus_factor is None for x in range(5))
    assert basel_traffic_light(12, 250).plus_factor == 1.00


def test_count_exceptions() -> None:
    pnl = [-1.0, -3.0, 2.0, -2.5, -2.0]
    assert count_exceptions(pnl, 2.0) == 2  # losses 3.0 and 2.5 exceed 2.0; a loss equal to VaR does not
    assert count_exceptions(pnl, [0.5, 3.0, 0.0, 2.0, 2.0]) == 2


# --- historical VaR and ES ------------------------------------------------------------------------

def _exact_es(pnl: np.ndarray, alpha: float) -> Fraction:
    """ES from its definition: the empirical loss quantile function integrated over (alpha, 1]."""
    losses = sorted(Fraction(-float(v)) for v in pnl)
    n, a = len(losses), Fraction(repr(alpha))
    total = Fraction(0)
    for i, loss in enumerate(losses):  # the quantile equals losses[i] on (i/n, (i+1)/n]
        lo, hi = max(Fraction(i, n), a), Fraction(i + 1, n)
        if hi > lo:
            total += (hi - lo) * loss
    return total / (1 - a)


@pytest.mark.parametrize(("n", "alpha"), [(250, 0.99), (100, 0.99), (1000, 0.975), (37, 0.95), (20, 0.95), (7, 0.9)])
def test_historical_against_numpy_and_the_exact_integral(n: int, alpha: float) -> None:
    rng = np.random.default_rng(n)
    pnl = rng.standard_t(4, size=n) * 1000.0
    pnl[: n // 5] = np.round(pnl[: n // 5])  # some ties
    pnl[1] = pnl[0]
    r = historical_var_es(pnl, alpha)
    assert r.var == float(np.quantile(-pnl, alpha, method="inverted_cdf"))
    exact = _exact_es(pnl, alpha)
    assert abs(r.es - float(exact)) <= 1e-12 * abs(float(exact))
    assert r.es >= r.var


def test_historical_es_is_the_tail_mean_when_the_tail_is_whole() -> None:
    pnl = -np.arange(1.0, 101.0)  # losses 1..100; at 95%, VaR is the 95th loss and ES the mean of 96..100
    r = historical_var_es(pnl, 0.95)
    assert (r.var, r.es) == (95.0, 98.0)


# --- normal and lognormal -------------------------------------------------------------------------

@pytest.mark.parametrize(("mean", "std", "alpha"), [(0.0, 1.0, 0.99), (12.5, 40.0, 0.975), (-3.0, 7.0, 0.95)])
def test_normal_against_scipy_and_the_integral(mean: float, std: float, alpha: float) -> None:
    r = normal_var_es(mean, std, alpha)
    assert r.var == pytest.approx(-mean + std * norm.ppf(alpha), rel=1e-14, abs=1e-12)
    integral, _ = integrate.quad(lambda u: -mean + std * norm.ppf(u), alpha, 1, epsabs=1e-13, epsrel=1e-12)
    assert r.es == pytest.approx(integral / (1 - alpha), rel=1e-9)


@pytest.mark.parametrize(("mu", "sigma", "h", "alpha"), [(0.08, 0.2, 10 / 252, 0.99), (0.0, 0.45, 1.0, 0.975),
                                                         (-0.05, 0.1, 0.5, 0.95)])
def test_lognormal_against_scipy_and_the_integral(mu: float, sigma: float, h: float, alpha: float) -> None:
    v0 = 1_000_000.0
    m, s = (mu - 0.5 * sigma**2) * h, sigma * math.sqrt(h)
    r = lognormal_var_es(v0, mu, sigma, h, alpha)
    # loss = V0 (1 - exp(X)) is decreasing in X: its alpha-quantile is at X's (1 - alpha)-quantile
    assert r.var == pytest.approx(v0 * (1 - lognorm.ppf(1 - alpha, s, scale=math.exp(m))), rel=1e-12)
    integral, _ = integrate.quad(lambda u: v0 * (1 - lognorm.ppf(1 - u, s, scale=math.exp(m))), alpha, 1,
                                 epsrel=1e-12, epsabs=1e-9, limit=200)
    assert r.es == pytest.approx(integral / (1 - alpha), rel=1e-8)


MC_LOGNORMAL = (1_000_000.0, 0.08, 0.25, 10 / 252, 0.99)


def test_monte_carlo_lognormal_against_the_closed_form() -> None:
    exact = lognormal_var_es(*MC_LOGNORMAL)
    for seed in range(5):
        mc = monte_carlo_lognormal_var_es(*MC_LOGNORMAL, n_paths=200_000, seed=seed)
        assert mc.standard_error_es is not None
        assert abs(mc.es - exact.es) <= 4 * mc.standard_error_es
        assert abs(mc.var / exact.var - 1) < 0.02


# --- Monte Carlo option prices --------------------------------------------------------------------

OPTIONS = [  # spot, strike, T, r, sigma, call
    (100.0, 100.0, 1.0, 0.05, 0.2, True), (100.0, 120.0, 0.5, 0.03, 0.3, True),
    (100.0, 80.0, 2.0, 0.01, 0.25, True), (100.0, 110.0, 1.0, 0.05, 0.2, False),
]


@pytest.mark.parametrize("opt", OPTIONS)
def test_monte_carlo_option_within_four_standard_errors(opt: tuple[float, float, float, float, float, bool]) -> None:
    *args, call = opt
    bs = black_scholes_reference(*args, is_call=call)
    for anti, cv in ((False, False), (True, False), (True, True)):
        mc = monte_carlo_european_option(*args, is_call=call, n_paths=200_000, seed=1, antithetic=anti,
                                         control_variate=cv)
        assert abs(mc.price - bs) <= 4 * mc.standard_error, (anti, cv)


def test_monte_carlo_intervals_cover_black_scholes_at_the_nominal_rate() -> None:
    args = OPTIONS[0][:5]
    bs = black_scholes_reference(*args)
    covered = sum(monte_carlo_european_option(*args, n_paths=10_000, seed=s).ci_low <= bs
                  <= monte_carlo_european_option(*args, n_paths=10_000, seed=s).ci_high for s in range(200))
    assert 180 <= covered <= 198  # 95% nominal; a binomial(200, 0.95) count lies in this range 99.8% of the time


def test_variance_reduction_lowers_the_standard_error() -> None:
    args = OPTIONS[0][:5]
    plain = monte_carlo_european_option(*args, n_paths=100_000, seed=3, antithetic=False, control_variate=False)
    both = monte_carlo_european_option(*args, n_paths=100_000, seed=3)
    assert both.standard_error < plain.standard_error / 2
    again = monte_carlo_european_option(*args, n_paths=100_000, seed=3)
    assert again.price == both.price  # seeded


# --- input validation -----------------------------------------------------------------------------

@pytest.mark.parametrize("call", [
    lambda: historical_var_es([1.0, float("nan")], 0.99),
    lambda: historical_var_es([], 0.99),
    lambda: historical_var_es([1.0, 2.0], 1.0),
    lambda: normal_var_es(0.0, -1.0),
    lambda: lognormal_var_es(-1.0, 0.0, 0.2, 1.0),
    lambda: monte_carlo_european_option(100.0, 100.0, 1.0, 0.05, 0.2, n_paths=101),
    lambda: basel_traffic_light(-1),
    lambda: basel_traffic_light(3, n=2),
    lambda: count_exceptions([1.0, 2.0], [1.0]),
])
def test_invalid_inputs_raise(call: object) -> None:
    with pytest.raises(ValueError):
        call()  # type: ignore[operator]


if __name__ == "__main__":
    print("Basel Table 2 cumulative probabilities (%):",
          [round(100 * basel_traffic_light(x).cumulative_probability, 4) for x in range(11)])
    worst = 0.0
    for n, alpha in [(250, 0.99), (100, 0.99), (1000, 0.975), (37, 0.95), (20, 0.95), (7, 0.9)]:
        rng = np.random.default_rng(n)
        pnl = rng.standard_t(4, size=n) * 1000.0
        pnl[: n // 5] = np.round(pnl[: n // 5])
        pnl[1] = pnl[0]
        exact = float(_exact_es(pnl, alpha))
        worst = max(worst, abs(historical_var_es(pnl, alpha).es - exact) / abs(exact))
    print(f"historical ES, worst relative difference from the exact integral: {worst:.1e}")
    for opt in OPTIONS:
        *args, call = opt
        bs = black_scholes_reference(*args, is_call=call)
        plain = monte_carlo_european_option(*args, is_call=call, n_paths=200_000, seed=1, antithetic=False,
                                            control_variate=False)
        both = monte_carlo_european_option(*args, is_call=call, n_paths=200_000, seed=1)
        print(f"{'call' if call else 'put'} S={args[0]} K={args[1]} T={args[2]}: BS {bs:.4f}, MC {both.price:.4f} "
              f"(SE {both.standard_error:.4f}; plain SE {plain.standard_error:.4f}, "
              f"{plain.standard_error / both.standard_error:.1f}x), |MC-BS|/SE {abs(both.price - bs) / both.standard_error:.2f}")
    args = OPTIONS[0][:5]
    bs = black_scholes_reference(*args)
    covered = 0
    for s in range(200):
        mc = monte_carlo_european_option(*args, n_paths=10_000, seed=s)
        covered += mc.ci_low <= bs <= mc.ci_high
    print(f"95% intervals covering Black-Scholes: {covered} of 200")
    exact_ln = lognormal_var_es(*MC_LOGNORMAL)
    mc_ln = monte_carlo_lognormal_var_es(*MC_LOGNORMAL, n_paths=200_000, seed=0)
    print(f"lognormal 10-day 99%: VaR {exact_ln.var:,.0f} (MC {mc_ln.var:,.0f}), ES {exact_ln.es:,.0f} "
          f"(MC {mc_ln.es:,.0f}, SE {mc_ln.standard_error_es:,.0f})")
