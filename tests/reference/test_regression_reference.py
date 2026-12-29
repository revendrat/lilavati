"""Reference checks for OLS with robust standard errors and its diagnostics (core/regression.py).

References:
- Stata's printed results for ``regress g_realinv g_realgdp L.realint, vce(robust)`` and
  ``newey g_realinv g_realgdp L.realint, lag(4)``, stored in statsmodels
  (``regression/tests/results/results_macro_ols_robust.py``), on statsmodels' public-domain US macro data.
- StataCorp, Time Series Reference Manual, "newey" (examples 1 and 2), and Base Reference Manual, "regress
  postestimation time series" (example 1), read 2026-12-29. Their datasets are not redistributed here: the test
  reads them from git-ignored ``data/raw/stata/`` (from stata-press.com/data/r19), found by SHA-256, and skips
  without them.
- The formulas those manuals give, recomputed in exact rational arithmetic on the binary value of each input.

Run ``uv run python tests/reference/test_regression_reference.py`` to print the figures quoted on
docs/validation/regression.md.
"""

from __future__ import annotations

import hashlib
import math
from fractions import Fraction
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from scipy import stats
from statsmodels.datasets import macrodata

from lilavati.core.market_timing import henriksson_merton_regression, treynor_mazuy_regression
from lilavati.core.regression import ols_regression, regression_diagnostics

STATA_DIR = Path(__file__).resolve().parents[2] / "data" / "raw" / "stata"
STATA_SHA256 = {
    "idle2": "b10d7a4933239208eb6c4837136afc52773a30f8b5370061b3aac84804751402",
    "auto": "32254db8bef87c718d787dc77e9450bc54d743dfc70da78e9f92df489aa86fd1",
    "klein": "7249a09f2d9fded554fae13dcaed79202d968eab6b8c3fd8e7ae50b742f2248a",
}


def _stata(name: str) -> pd.DataFrame:
    path = STATA_DIR / f"{name}.dta"
    if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest() != STATA_SHA256[name]:
        pytest.skip(f"{name}.dta (stata-press.com/data/r19) is not in data/raw/stata (git-ignored)")
    return pd.read_stata(path).astype({"make": str} if name == "auto" else {})


# ------------------------------------------------------------------------------------- Stata's printed results

# (coefficient, standard error, t, p-value, lower, upper), in the order growth, rate, constant.
STATA_ROBUST = [
    (4.3742216647032, .32355452428856, 13.519272136038, 5.703151404e-30, 3.7361862031101, 5.0122571262963),
    (-.61399696947899, .32772840315987, -1.8734933059173, .06246625509181, -1.2602631388273, .0322691998693),
    (-9.4816727746549, 1.3690593206013, -6.9256843965613, 5.860240898e-11, -12.181398261383, -6.7819472879264)]
STATA_NEWEY_4 = [
    (4.3742216647032, .33125644884286, 13.204940401864, 5.282334606e-29, 3.7209983425819, 5.0274449868245),
    (-.61399696947899, .29582347593197, -2.0755518727668, .03922090940364, -1.1973480087863, -.03064593017165),
    (-9.4816727746549, 1.1859338087713, -7.9951112823729, 1.036821797e-13, -11.820282709911, -7.1430628393989)]


def _macro() -> tuple[np.ndarray, dict[str, np.ndarray]]:
    d = macrodata.load_pandas().data
    growth = 400 * np.diff(np.log(d["realgdp"].to_numpy()))
    investment = 400 * np.diff(np.log(d["realinv"].to_numpy()))
    return investment, {"growth": growth, "rate": d["realint"].to_numpy()[:-1]}


def worst_stata_error() -> float:
    y, x = _macro()
    worst = 0.0
    for table, kw in ((STATA_ROBUST, {"cov_type": "HC1"}), (STATA_NEWEY_4, {"cov_type": "HAC", "hac_lags": 4})):
        r = ols_regression(y, x, **kw)
        for name, printed in zip(("growth", "rate", "const"), table, strict=True):
            got = (r.coefficients[name], r.standard_errors[name], r.t_statistics[name], r.p_values[name],
                   *r.confidence_intervals[name])
            worst = max(worst, *(abs(g / p - 1) for g, p in zip(got, printed, strict=True)))
    return worst


def test_stata_robust_and_newey_on_public_macro_data() -> None:
    y, x = _macro()
    r = ols_regression(y, x)
    assert (r.n_obs, r.df_resid) == (202, 199)
    # Stata: r2 = .6769775594319385, r2_a = .6737311027428123
    assert r.r_squared == pytest.approx(.6769775594319385, rel=1e-10)
    assert r.adjusted_r_squared == pytest.approx(.6737311027428123, rel=1e-10)
    assert worst_stata_error() < 1e-8


def test_stata_newey_manual_examples() -> None:
    idle = _stata("idle2")
    r = ols_regression(idle["usr"], {"idle": idle["idle"]}, cov_type="HAC", hac_lags=3)  # newey usr idle, lag(3)
    assert round(r.coefficients["idle"], 7) == -.2281501 and round(r.standard_errors["idle"], 7) == .0690927
    assert round(r.coefficients["const"], 5) == 23.13483 and round(r.standard_errors["const"], 6) == 6.327031
    low, high = r.confidence_intervals["idle"]
    assert round(low, 7) == -.3696801 and round(high, 5) == -.08662
    auto = _stata("auto")
    x = {"weight": auto["weight"], "displacement": auto["displacement"]}
    for kw in ({"cov_type": "HAC", "hac_lags": 0}, {"cov_type": "HC1"}):  # newey, lag(0) = regress, vce(robust)
        r = ols_regression(auto["price"], x, **kw)
        assert round(r.standard_errors["weight"], 7) == .7808755
        assert round(r.standard_errors["displacement"], 6) == 7.436967
        assert round(r.standard_errors["const"], 3) == 1129.602


def test_stata_serial_correlation_manual_example() -> None:
    klein = _stata("klein")
    r = regression_diagnostics(klein["consump"], {"wagegovt": klein["wagegovt"]}, serial_lags=1)
    assert round(r.durbin_watson, 7) == .3217998
    # Stata's "small" option prints the statistic over its lags as F(1, 19) = 14.264 (the same n R^2).
    assert round(r.breusch_godfrey, 3) == 14.264
    y = klein["consump"].to_numpy()  # then with two lags of consumption: 0.107 and 2 x 0.358
    x = {"wagegovt": klein["wagegovt"].to_numpy()[2:], "l1": y[1:-1], "l2": y[:-2]}
    assert round(regression_diagnostics(y[2:], x, serial_lags=1).breusch_godfrey, 3) == .107
    assert round(regression_diagnostics(y[2:], x, serial_lags=2).breusch_godfrey / 2, 3) == .358


# ------------------------------------------------------------------------------------- exact rational arithmetic

Matrix = list[list[Fraction]]


def _inverse(a: Matrix) -> Matrix:
    n = len(a)
    m = [row[:] + [Fraction(int(i == j)) for j in range(n)] for i, row in enumerate(a)]
    for c in range(n):
        p = next(r for r in range(c, n) if m[r][c] != 0)
        m[c], m[p] = m[p], m[c]
        m[c] = [v / m[c][c] for v in m[c]]
        for r in range(n):
            if r != c and m[r][c] != 0:
                m[r] = [v - m[r][c] * w for v, w in zip(m[r], m[c], strict=True)]
    return [row[n:] for row in m]


def _exact_fit(y: list[Fraction], rows: Matrix) -> tuple[list[Fraction], list[Fraction], Matrix]:
    k = len(rows[0])
    inv = _inverse([[sum((r[i] * r[j] for r in rows), Fraction(0)) for j in range(k)] for i in range(k)])
    xty = [sum((r[i] * v for r, v in zip(rows, y, strict=True)), Fraction(0)) for i in range(k)]
    beta = [sum((inv[i][j] * xty[j] for j in range(k)), Fraction(0)) for i in range(k)]
    return beta, [v - sum(b * c for b, c in zip(beta, r, strict=True)) for v, r in zip(y, rows, strict=True)], inv


def _exact_r2(y: list[Fraction], rows: Matrix) -> Fraction:
    resid = _exact_fit(y, rows)[1]
    mean = sum(y, Fraction(0)) / len(y)
    return 1 - sum(e * e for e in resid) / sum((v - mean) ** 2 for v in y)


def exact_regression(y: np.ndarray, columns: list[np.ndarray], lags: int) -> dict:
    """The manuals' formulas: coefficients, every covariance type's variances, and the diagnostics."""
    yy = [Fraction(float(v)) for v in y]
    rows = [[Fraction(1)] + [Fraction(float(c[t])) for c in columns] for t in range(len(y))]
    n, k = len(rows), len(rows[0])
    beta, e, inv = _exact_fit(yy, rows)
    lev = [sum(r[i] * inv[i][j] * r[j] for i in range(k) for j in range(k)) for r in rows]

    def sandwich(meat: Matrix) -> list[Fraction]:
        return [sum(inv[i][a] * meat[a][b] * inv[b][i] for a in range(k) for b in range(k)) for i in range(k)]

    def white(scale: list[Fraction]) -> Matrix:
        return [[sum(s * r[i] * r[j] for s, r in zip(scale, rows, strict=True)) for j in range(k)] for i in range(k)]

    e2 = [v * v for v in e]
    newey = white(e2)
    for lag in range(1, lags + 1):
        weight = 1 - Fraction(lag, lags + 1)
        for i in range(k):
            for j in range(k):
                newey[i][j] += weight * sum(e[t] * e[t - lag] * (rows[t][i] * rows[t - lag][j]
                                                                 + rows[t - lag][i] * rows[t][j])
                                            for t in range(lag, n))
    small = Fraction(n, n - k)
    variances = {
        "nonrobust": [sum(e2) / (n - k) * inv[i][i] for i in range(k)],
        "HC0": sandwich(white(e2)),
        "HC1": [small * v for v in sandwich(white(e2))],
        "HC2": sandwich(white([v / (1 - h) for v, h in zip(e2, lev, strict=True)])),
        "HC3": sandwich(white([v / (1 - h) ** 2 for v, h in zip(e2, lev, strict=True)])),
        "HAC": [small * v for v in sandwich(newey)],
    }
    auxiliary = [r + [e[t - lag] if t >= lag else Fraction(0) for lag in range(1, lags + 1)]
                 for t, r in enumerate(rows)]
    vif = [1 / (1 - _exact_r2([r[j] for r in rows], [r[:j] + r[j + 1:] for r in rows])) for j in range(1, k)]
    return {"beta": beta, "var": variances, "r2": _exact_r2(yy, rows),
            "dw": sum((e[t] - e[t - 1]) ** 2 for t in range(1, n)) / sum(e2),
            "bg": n * _exact_r2(e, auxiliary), "bp": n * _exact_r2(e2, rows), "vif": vif}


def _sample(seed: int) -> tuple[np.ndarray, dict[str, np.ndarray], int]:
    """Two or three regressors of very different scale; errors autocorrelated, their spread moving with x1."""
    rng = np.random.default_rng(2_000 + seed)
    n, lags = int(rng.integers(20, 41)), int(rng.integers(1, 6))
    x = {"x1": rng.normal(0.01, 0.04, n), "gdp": 2.1e10 * (1 + 0.1 * rng.standard_normal(n))}
    if seed % 2:
        x["x3"] = 40 * x["x1"] + rng.normal(0, 1, n)
    e = np.zeros(n)
    for t in range(n):
        e[t] = (0.6 * e[t - 1] if t else 0.0) + rng.normal(0, 0.5 + 8 * abs(x["x1"][t]))
    return 3 + 5 * x["x1"] + 1e-10 * x["gdp"] + e, x, lags


def _rel(a: float, b: Fraction) -> float:
    return float(abs(Fraction(a) - b) / abs(b))


def worst_exact_errors(seeds: range = range(12)) -> dict[str, float]:
    worst: dict[str, float] = {}

    def note(key: str, value: float) -> None:
        worst[key] = max(worst.get(key, 0.0), value)

    for seed in seeds:
        y, x, lags = _sample(seed)
        ref = exact_regression(y, list(x.values()), lags)
        for cov, variances in ref["var"].items():
            r = ols_regression(y, x, cov_type=cov, hac_lags=lags if cov == "HAC" else None)
            for name, b, v in zip(r.names, ref["beta"], variances, strict=True):
                note("coefficients", _rel(r.coefficients[name], b))
                note(f"{cov} variances", _rel(r.standard_errors[name] ** 2, v))
                t = float(b) / math.sqrt(v)
                note("p-values", abs(r.p_values[name] / (2 * stats.t.sf(abs(t), r.df_resid)) - 1))
            note("R2", _rel(r.r_squared, ref["r2"]))
        d = regression_diagnostics(y, x, serial_lags=lags)
        note("Durbin-Watson", _rel(d.durbin_watson, ref["dw"]))
        note("Breusch-Godfrey", _rel(d.breusch_godfrey, ref["bg"]))
        note("Breusch-Pagan", _rel(d.breusch_pagan, ref["bp"]))
        note("diagnostic p-values", abs(d.breusch_godfrey_p_value / stats.chi2.sf(float(ref["bg"]), lags) - 1))
        note("diagnostic p-values", abs(d.breusch_pagan_p_value / stats.chi2.sf(float(ref["bp"]), len(x)) - 1))
        for got, v in zip(d.variance_inflation_factors.values(), ref["vif"], strict=True):
            note("VIF", _rel(got, v))
    return worst


def test_every_statistic_matches_exact_arithmetic() -> None:
    worst = worst_exact_errors()
    assert len(worst) == 14
    assert max(worst.values()) < 1e-9, worst


@pytest.mark.parametrize("fit", [treynor_mazuy_regression, henriksson_merton_regression])
def test_market_timing_hac_matches_exact_arithmetic(fit) -> None:
    rng = np.random.default_rng(3)
    x = rng.normal(0.006, 0.045, 40)
    rp = 0.001 + 0.9 * x + np.convolve(rng.normal(0, 0.01, 42), np.ones(3) / 3, mode="valid")
    term = x * x if fit is treynor_mazuy_regression else np.maximum(0.0, -x)
    ref = exact_regression(rp, [x, term], 2)
    res = fit(rp, x, cov_type="HAC", hac_lags=2)
    for key, v in zip(("alpha", "beta", "timing"), ref["var"]["HAC"], strict=True):
        assert _rel(res.standard_errors[key] ** 2, v) < 1e-9
    assert res.hac_lags == 2 and res.cov_type == "HAC"


# ------------------------------------------------------------------------------------- behaviour in repeated samples


def _ar1(rng: np.random.Generator, n: int, phi: float) -> np.ndarray:
    e = rng.standard_normal(n + 50)
    for t in range(1, n + 50):
        e[t] += phi * e[t - 1]
    return e[50:]


def rejection_rates(phi: float, n: int, lags: int, trials: int, seed: int) -> dict[str, float]:
    """Share of samples in which a true zero slope is rejected at 5 per cent; x and the error are AR(1)."""
    rng = np.random.default_rng(seed)
    hits = {"nonrobust": 0, "HC1": 0, "HAC": 0}
    for _ in range(trials):
        y, x = _ar1(rng, n, phi), {"x": _ar1(rng, n, phi)}
        for cov in hits:
            r = ols_regression(y, x, cov_type=cov, hac_lags=lags if cov == "HAC" else None)
            hits[cov] += r.p_values["x"] <= 0.05
    return {k: v / trials for k, v in hits.items()}


def test_hac_reduces_but_does_not_remove_over_rejection() -> None:
    rates = rejection_rates(phi=0.7, n=200, lags=8, trials=400, seed=1)
    # Large-sample variance ratio (1 + phi^2) / (1 - phi^2) = 2.92: classical t tests at 1.96 reject with
    # probability 2 P(Z > 1.96 / sqrt(2.92)) = 0.25.
    assert 0.17 <= rates["nonrobust"] <= 0.33 and rates["HC1"] >= 0.17
    assert 0.03 <= rates["HAC"] <= 0.15


def test_diagnostics_reject_at_about_the_nominal_rate_when_nothing_is_wrong() -> None:
    rng = np.random.default_rng(8)
    serial = hetero = 0
    for _ in range(400):
        d = regression_diagnostics(rng.standard_normal(150), {"x": rng.standard_normal(150)}, serial_lags=2)
        serial += d.breusch_godfrey_p_value <= 0.05
        hetero += d.breusch_pagan_p_value <= 0.05
    assert 0.02 <= serial / 400 <= 0.09 and 0.02 <= hetero / 400 <= 0.09


if __name__ == "__main__":
    print(f"worst relative difference from Stata's stored results (macro data): {worst_stata_error():.1e}")
    for label, value in worst_exact_errors().items():
        print(f"worst relative error against exact arithmetic, {label}: {value:.1e}")
    for phi, size, bandwidth in ((0.0, 200, 8), (0.7, 200, 8), (0.9, 200, 8), (0.9, 200, 20), (0.9, 1000, 20)):
        r = rejection_rates(phi, size, bandwidth, trials=1000, seed=20261229)
        print(f"true zero slope rejected at 5%, phi {phi}, n {size}, {bandwidth} lags: "
              + ", ".join(f"{k} {v:.1%}" for k, v in r.items()))
