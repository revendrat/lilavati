"""Reference checks for the market-timing tests (core/market_timing.py).

References:
- Henriksson, R. D. and Merton, R. C. (1981), "On market timing and investment performance part II: statistical
  procedures for evaluating forecasting skills", MIT Sloan working paper 1202-81 (April 1981), Internet Archive
  item ``onmarkettimingin00henr`` (contributed by MIT Libraries); published in Journal of Business 54(4). Tables II.1-II.3 (pp. 15-17) give the critical numbers of correct down forecasts at 99 per cent
  for 27 designs; equations (22)-(24) give the large-sample regression coefficients of a timer.
- The hypergeometric tails of equation (6) summed in exact integer arithmetic (the engine uses SciPy).
- OLS and the HC0-HC3 covariances from their definitions (statsmodels' documented formulas), recomputed in
  exact rational arithmetic on the binary value of each float input.

Run ``uv run python tests/reference/test_market_timing_reference.py`` to print the worst errors quoted on
docs/validation/market_timing.md.
"""

from __future__ import annotations

import math
from fractions import Fraction

import numpy as np
import pytest
from scipy import stats

from lilavati.core.market_timing import (
    henriksson_merton_critical_values,
    henriksson_merton_regression,
    henriksson_merton_test,
    treynor_mazuy_regression,
)

# Henriksson and Merton (1981), Tables II.1-II.3, "True Distribution" columns:
# (N, N_1, n, required n_1, total correct forecasts, n_1/N_1 + (1 - n_2/N_2) as printed).
HM_TABLES = [
    (50, 25, 25, 18, 36, 1.44), (50, 35, 25, 22, 34, 1.43), (50, 15, 25, 12, 34, 1.43),
    (50, 25, 15, 12, 34, 1.36), (50, 25, 35, 22, 34, 1.36), (50, 15, 15, 9, 38, 1.43),
    (50, 15, 35, 15, 30, 1.43), (50, 35, 15, 15, 30, 1.43), (50, 35, 35, 29, 38, 1.43),
    (100, 50, 50, 32, 64, 1.28), (100, 75, 50, 43, 61, 1.29), (100, 25, 50, 18, 61, 1.29),
    (100, 50, 75, 43, 61, 1.22), (100, 50, 25, 18, 61, 1.22), (100, 25, 25, 12, 74, 1.31),
    (100, 25, 75, 24, 48, 1.28), (100, 75, 25, 24, 48, 1.28), (100, 75, 75, 62, 74, 1.31),
    (200, 100, 100, 59, 118, 1.18), (200, 50, 100, 33, 116, 1.21), (200, 150, 100, 83, 116, 1.21),
    (200, 100, 150, 83, 116, 1.16), (200, 100, 50, 33, 116, 1.16), (200, 50, 50, 20, 140, 1.20),
    (200, 50, 150, 44, 88, 1.17), (200, 150, 50, 44, 88, 1.17), (200, 150, 150, 120, 140, 1.20),
]
# The same tables' "Normal Approximation" required n_1, in the same order.
HM_NORMAL = [18, 22, 12, 12, 22, 9, 15, 15, 29, 32, 44, 19, 44, 19, 12, 24, 24, 62,
             60, 34, 84, 84, 34, 20, 45, 45, 120]


def _design(n_obs: int, down: int, n: int, n1: int) -> tuple[list[int], list[float]]:
    """Forecasts and market excess returns with N_1 = down, n down forecasts, n_1 of them correct."""
    market = [-0.01] * down + [0.01] * (n_obs - down)
    forecasts = [0] * n1 + [1] * (down - n1) + [0] * (n - n1) + [1] * (n_obs - down - (n - n1))
    return forecasts, market


@pytest.mark.parametrize(("n_obs", "down", "n", "required", "total_correct", "printed_sum"), HM_TABLES)
def test_critical_values_match_henriksson_merton_tables(n_obs, down, n, required, total_correct, printed_sum):
    cv = henriksson_merton_critical_values(n_obs, down, n, 0.99)
    assert cv.one_tail == required
    # The printed totals and sums confirm the reading of n_2 (down forecasts in up markets) and p_2 = 1 - n_2/N_2.
    forecasts, market = _design(n_obs, down, n, required)
    res = henriksson_merton_test(forecasts, market)
    assert res.correct_down + (res.up_markets - res.incorrect_up) == total_correct
    assert abs(res.p1_plus_p2 - printed_sum) <= 0.005 + 1e-12
    # At the critical value the test rejects at 1 per cent, one below it does not.
    assert res.p_value_one_sided <= 0.01
    below = henriksson_merton_test(*_design(n_obs, down, n, required - 1))
    assert below.p_value_one_sided > 0.01


def _normal_critical(mean: float, std: float, upper: int) -> int | None:
    z = stats.norm.isf(0.01)
    for x in range(upper + 1):
        if (x - 0.5 - mean) / std >= z:
            return x
    return None


def test_normal_approximation_column_uses_the_hypergeometric_variance():
    """The paper's normal column follows from the mean (10a) and the variance n N_1 N_2 (N - n) / (N^2 (N - 1))
    with a continuity correction of one half in 22 of 27 rows; the other five (N = 200, N_1 or n = 100) are
    printed one higher, which we cannot explain. The variance printed as (10b), with n_1 for n, would depend on
    the outcome itself and reproduces none of the column."""
    mismatched = []
    for (n_obs, down, n, *_), printed in zip(HM_TABLES, HM_NORMAL, strict=True):
        res = henriksson_merton_test(*_design(n_obs, down, n, max(0, n - (n_obs - down))))
        got = _normal_critical(res.expected_correct_down, res.std_correct_down, min(down, n))
        if got != printed:
            mismatched.append((n_obs, down, n, printed, got))
    assert mismatched == [(200, 100, 100, 60, 59), (200, 50, 100, 34, 33), (200, 150, 100, 84, 83),
                          (200, 100, 150, 84, 83), (200, 100, 50, 34, 33)]


def _random_forecast_cases(count: int, seed: int):
    rng = np.random.default_rng(seed)
    for _ in range(count):
        n_obs = int(rng.integers(8, 400))
        market = rng.normal(0.004, 0.045, n_obs)
        market[rng.random(n_obs) < 0.05] = 0.0  # exact zeros are down markets
        skill = rng.uniform(0.3, 0.8)
        right = rng.random(n_obs) < skill
        forecasts = np.where(right, market > 0, market <= 0).astype(int)
        if 0 < int((market <= 0).sum()) < n_obs:
            yield forecasts, market


def _exact_tails(res) -> tuple[Fraction, Fraction]:
    """P(n_1 or more) and P(n_1 or fewer) from equation (6), summed in exact integer arithmetic."""
    n_obs, down, n, n1 = res.n_obs, res.down_markets, res.forecasts_down, res.correct_down
    up = n_obs - down
    support = range(max(0, n - up), min(down, n) + 1)
    weight = {k: math.comb(down, k) * math.comb(up, n - k) for k in support}
    total = math.comb(n_obs, n)
    return (Fraction(sum(w for k, w in weight.items() if k >= n1), total),
            Fraction(sum(w for k, w in weight.items() if k <= n1), total))


def worst_p_value_error(count: int = 300, seed: int = 20261225) -> float:
    worst = 0.0
    for forecasts, market in _random_forecast_cases(count, seed):
        res = henriksson_merton_test(forecasts, market)
        upper, lower = _exact_tails(res)
        two = min(Fraction(1), 2 * min(upper, lower))
        worst = max(worst, float(abs(Fraction(res.p_value_one_sided) - upper) / upper),
                    float(abs(Fraction(res.p_value_two_sided) - two) / two))
    return worst


def test_p_values_agree_with_the_exact_hypergeometric_sum():
    assert worst_p_value_error() < 1e-9


def test_asymmetric_design_maps_scipy_arguments():
    # SciPy's hypergeom(M, n, N) is symmetric in n and N (successes and draws), but passing the period count
    # in any other place, or N_2 for N_1, changes the tail here.
    forecasts, market = _design(30, 8, 17, 7)
    res = henriksson_merton_test(forecasts, market)
    exact = Fraction(sum(math.comb(8, k) * math.comb(22, 17 - k) for k in range(7, 9)), math.comb(30, 17))
    assert res.p_value_one_sided == pytest.approx(float(exact), rel=1e-12)
    assert _exact_tails(res)[0] == exact


def test_exact_boundary_counts_as_rejection():
    # N = 5, N_1 = 2, n = 2: P(n_1 = 2) = C(2,2) C(3,0) / C(5,2) = 1/10 exactly, and 1 - 0.9 is 0.09999999999999998
    # in floats. The tail equals 1 - confidence, which footnote 6 counts as "does not exceed".
    assert henriksson_merton_critical_values(5, 2, 2, 0.9).one_tail == 2
    assert henriksson_merton_critical_values(5, 2, 2, Fraction(9, 10)).one_tail == 2
    assert henriksson_merton_critical_values(5, 2, 2, 0.91).one_tail is None


def test_stopped_clock_and_perfect_forecaster():
    market = [0.02] * 40 + [-0.01] * 10  # up markets in 80 per cent of periods
    always_up = henriksson_merton_test([1] * 50, market)
    assert always_up.p1_plus_p2 == 1.0  # the hit rate is 0.8, but the forecasts carry no information
    assert always_up.p_value_one_sided == 1.0
    assert always_up.z_statistic is None
    perfect = henriksson_merton_test([1] * 40 + [0] * 10, market)
    assert perfect.p1_plus_p2 == 2.0
    assert perfect.p_value_one_sided == pytest.approx(1 / math.comb(50, 10), rel=1e-15)


def test_zero_market_excess_is_a_down_market():
    # Paper: N_1 counts Z_M <= R. Two zeros forecast as down are correct down forecasts.
    res = henriksson_merton_test([0, 0, 1, 1, 0], [0.0, 0.0, 0.03, 0.01, 0.02])
    assert (res.down_markets, res.correct_down, res.incorrect_up) == (2, 2, 1)


def test_exact_test_size_under_no_skill():
    """Forecasts independent of the market: the exact conditional test rejects at most 1 per cent of the time."""
    rng = np.random.default_rng(7)
    rejections = trials = 0
    while trials < 2000:
        market = rng.normal(0.005, 0.04, 60)
        forecasts = (rng.random(60) < 0.6).astype(int)
        if 0 < int((market <= 0).sum()) < 60:
            trials += 1
            rejections += henriksson_merton_test(forecasts, market).p_value_one_sided <= 0.01
    assert rejections / trials <= 0.01 + 3 * math.sqrt(0.01 * 0.99 / trials)


# ------------------------------------------------------------------------------------- regressions, exact OLS


def _solve(a: list[list[Fraction]], b: list[Fraction]) -> list[Fraction]:
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for c in range(n):
        p = next(r for r in range(c, n) if m[r][c] != 0)
        m[c], m[p] = m[p], m[c]
        for r in range(n):
            if r != c and m[r][c] != 0:
                f = m[r][c] / m[c][c]
                m[r] = [m[r][k] - f * m[c][k] for k in range(n + 1)]
    return [m[i][n] / m[i][i] for i in range(n)]


def _inverse(a: list[list[Fraction]]) -> list[list[Fraction]]:
    n = len(a)
    cols = [_solve(a, [Fraction(int(i == j)) for i in range(n)]) for j in range(n)]
    return [[cols[j][i] for j in range(n)] for i in range(n)]


def exact_ols(y: np.ndarray, columns: list[np.ndarray]) -> dict:
    """Coefficients, R^2 and the nonrobust and HC0-HC3 coefficient variances, in exact rational arithmetic."""
    n, k = len(y), len(columns) + 1
    rows = [[Fraction(1)] + [Fraction(float(c[i])) for c in columns] for i in range(n)]
    yy = [Fraction(float(v)) for v in y]
    xtx = [[sum(r[i] * r[j] for r in rows) for j in range(k)] for i in range(k)]
    inv = _inverse(xtx)
    xty = [sum(rows[t][i] * yy[t] for t in range(n)) for i in range(k)]
    beta = [sum(inv[i][j] * xty[j] for j in range(k)) for i in range(k)]
    resid = [yy[t] - sum(rows[t][i] * beta[i] for i in range(k)) for t in range(n)]
    rss = sum(e * e for e in resid)
    ybar = sum(yy) / n
    tss = sum((v - ybar) ** 2 for v in yy)
    lev = [sum(rows[t][i] * inv[i][j] * rows[t][j] for i in range(k) for j in range(k)) for t in range(n)]

    def sandwich(scale: list[Fraction]) -> list[Fraction]:
        meat = [[sum(scale[t] * rows[t][i] * rows[t][j] for t in range(n)) for j in range(k)] for i in range(k)]
        return [sum(inv[i][a] * meat[a][b] * inv[b][i] for a in range(k) for b in range(k)) for i in range(k)]

    e2 = [e * e for e in resid]
    var = {
        "nonrobust": [rss / (n - k) * inv[i][i] for i in range(k)],
        "HC0": sandwich(e2),
        "HC1": [v * n / (n - k) for v in sandwich(e2)],
        "HC2": sandwich([e2[t] / (1 - lev[t]) for t in range(n)]),
        "HC3": sandwich([e2[t] / (1 - lev[t]) ** 2 for t in range(n)]),
    }
    return {"beta": beta, "var": var, "r2": 1 - rss / tss, "df": n - k}


def _rel(a: float, b: Fraction) -> float:
    return abs(Fraction(a) - b) / max(abs(b), Fraction(1, 10**300))


def worst_regression_errors(seeds: range = range(6)) -> dict[str, float]:
    worst = {"coefficients": 0.0, "variances": 0.0, "p_values": 0.0}
    for seed in seeds:
        rng = np.random.default_rng(1000 + seed)
        n = int(rng.integers(24, 61))
        x = rng.normal(0.006, 0.045, n)
        rp = 0.001 + 0.9 * x + 0.3 * np.maximum(0.0, -x) + rng.normal(0, 0.01 + 0.2 * np.abs(x), n)
        for fit_fn, term in ((treynor_mazuy_regression, x * x), (henriksson_merton_regression, np.maximum(0, -x))):
            ref = exact_ols(rp, [x, term])
            for cov in ("nonrobust", "HC0", "HC1", "HC2", "HC3"):
                res = fit_fn(rp, x, cov_type=cov)
                est = [res.alpha, res.beta, res.timing]
                ses = [res.standard_errors[k] for k in ("alpha", "beta", "timing")]
                for i in range(3):
                    worst["coefficients"] = max(worst["coefficients"], float(_rel(est[i], ref["beta"][i])))
                    worst["variances"] = max(worst["variances"], float(_rel(ses[i] ** 2, ref["var"][cov][i])))
                t_timing = float(ref["beta"][2]) / math.sqrt(float(ref["var"][cov][2]))
                p_two = 2 * stats.t.sf(abs(t_timing), ref["df"])
                p_one = stats.t.sf(t_timing, ref["df"])
                worst["p_values"] = max(worst["p_values"], abs(res.p_values["timing"] - p_two) / p_two,
                                        abs(res.timing_p_value_one_sided - p_one) / p_one)
                assert res.r_squared == pytest.approx(float(ref["r2"]), rel=1e-10)
    return worst


def test_regressions_match_exact_ols_and_covariance_definitions():
    worst = worst_regression_errors()
    assert worst["coefficients"] < 1e-9
    assert worst["variances"] < 1e-9
    assert worst["p_values"] < 1e-8


def test_down_market_beta_equals_the_papers_equivalent_form():
    """Henriksson and Merton's equivalent regression on min(0, x) and max(0, x) (their second eq. 25) has the
    down-market beta as the coefficient of min(0, x) and the up-market beta as that of max(0, x)."""
    rng = np.random.default_rng(3)
    x = rng.normal(0.005, 0.04, 50)
    rp = 0.7 * x + 0.2 * np.maximum(0, -x) + rng.normal(0, 0.01, 50)
    ref = exact_ols(rp, [np.minimum(0.0, x), np.maximum(0.0, x)])
    res = henriksson_merton_regression(rp, x)
    assert float(_rel(res.down_market_beta, ref["beta"][1])) < 1e-9
    assert float(_rel(res.beta, ref["beta"][2])) < 1e-9
    assert float(_rel(res.alpha, ref["beta"][0])) < 1e-9


# ------------------------------------------------------------------------------------- simulated timers


def test_henriksson_merton_coefficients_converge_to_equations_22_to_24():
    """A timer with beta eta_1 = 0.5 after a down forecast and eta_2 = 1.2 after an up forecast, right with
    probability p_1 = 0.7 in down markets and p_2 = 0.6 in up markets, and selectivity lambda = 0.001:
    beta_1 = p_2 eta_2 + (1 - p_2) eta_1 = 0.92, beta_2 = (p_1 + p_2 - 1)(eta_2 - eta_1) = 0.21, alpha = 0.001.
    """
    rng = np.random.default_rng(20261225)
    size, p1, p2, eta1, eta2, lam = 400_000, 0.7, 0.6, 0.5, 1.2, 0.001
    x = rng.normal(0.005, 0.045, size)
    u = rng.random(size)
    forecast_up = np.where(x > 0, u < p2, u >= p1)
    rp = lam + np.where(forecast_up, eta2, eta1) * x + rng.normal(0, 0.01, size)
    res = henriksson_merton_regression(rp, x)
    for est, key, plim in ((res.beta, "beta", 0.92), (res.timing, "timing", 0.21), (res.alpha, "alpha", 0.001)):
        assert abs(est - plim) <= 4 * res.standard_errors[key]
        assert res.standard_errors[key] < 0.005
    assert abs(res.down_market_beta - (p1 * eta1 + (1 - p1) * eta2)) < 0.01  # eq. (26a): 0.71
    assert res.timing_p_value_one_sided < 1e-10
    # The same forecasts, observed, give the nonparametric test's p_1 and p_2.
    test = henriksson_merton_test(forecast_up.astype(int), x)
    assert abs(test.p1 - p1) < 0.005 and abs(test.p2 - p2) < 0.005


def test_treynor_mazuy_gamma_recovers_a_linear_beta_rule():
    """beta(t) = b + theta (x(t) + noise) gives E[r_p | x] = lambda + b x + theta x^2 exactly, so gamma -> theta."""
    rng = np.random.default_rng(11)
    size, b, theta, lam = 400_000, 0.9, 4.0, 0.0005
    x = rng.normal(0.005, 0.045, size)
    beta_t = b + theta * (x + rng.normal(0, 0.03, size))
    rp = lam + beta_t * x + rng.normal(0, 0.01, size)
    res = treynor_mazuy_regression(rp, x)
    for est, key, plim in ((res.timing, "timing", theta), (res.beta, "beta", b), (res.alpha, "alpha", lam)):
        assert abs(est - plim) <= 4 * res.standard_errors[key]
    assert res.standard_errors["timing"] < 0.05


def test_no_timing_is_rejected_at_about_the_nominal_rate():
    rng = np.random.default_rng(5)
    rejections = {"tm": 0, "hm": 0}
    trials = 400
    for _ in range(trials):
        x = rng.normal(0.006, 0.045, 120)
        rp = 0.001 + 0.95 * x + rng.normal(0, 0.012, 120)
        rejections["tm"] += treynor_mazuy_regression(rp, x).p_values["timing"] <= 0.05
        rejections["hm"] += henriksson_merton_regression(rp, x).p_values["timing"] <= 0.05
    for count in rejections.values():
        assert 0.02 <= count / trials <= 0.09


if __name__ == "__main__":
    print(f"worst relative p-value error against the exact sums (300 cases): {worst_p_value_error():.1e}")
    for name, value in worst_regression_errors().items():
        print(f"worst relative {name} error against exact OLS: {value:.1e}")
