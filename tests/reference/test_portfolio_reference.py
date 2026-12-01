"""Reference tests for Black-Litterman and hierarchical risk parity (core/execution.py).

Sources (each expected value cites its table or page):

* López de Prado, M. (2016), "Building Diversified Portfolios that Outperform Out of Sample",
  Journal of Portfolio Management 42(4), 59-69; SSRN 2708678, version of 23 May 2016 (page numbers
  below are that version's). Stage 1 Examples 1-6 (p. 5-6); the numerical example, Exhibit 7.
* Idzorek, T. M. (2004), "A Step-by-Step Guide to the Black-Litterman Model", draft of 20 July 2004
  (Zephyr Associates). Table 1 (implied returns), Table 4 (view variances), Table 5 (covariance),
  Table 6 (posterior returns and weights).
* He, G. and Litterman, R. (1999), "The Intuition Behind Black-Litterman Model Portfolios", Goldman
  Sachs Investment Management Research. Tables 1 and 2 (p. 16).

Cross-check (not the reference): PyPortfolioOpt 1.6 (Martin 2021, JOSS 6(61), 3066), a test-only dependency.

Tolerances: the sources print rounded values, so each comparison allows the printing precision plus
the rounding of the printed inputs; the measured deviations are in docs/validation/execution.md.
"""

from __future__ import annotations

import random

import numpy as np
import pandas as pd
import pytest

from lilavati.core.execution import ExecutionEngine

# --------------------------------------------------------------------------------------------------
# Hierarchical risk parity: López de Prado (2016)
# --------------------------------------------------------------------------------------------------


def test_hrp_distance_matrices_match_paper_examples_1_and_2() -> None:
    # p. 5, Example 1 (d) and Example 2 (d~), printed to four decimals.
    corr = [[1.0, 0.7, 0.2], [0.7, 1.0, -0.2], [0.2, -0.2, 1.0]]
    d, d_tilde = ExecutionEngine.hrp_distance_matrices(corr)
    expected_d = [[0, 0.3873, 0.6325], [0.3873, 0, 0.7746], [0.6325, 0.7746, 0]]
    expected_d_tilde = [[0, 0.5659, 0.9747], [0.5659, 0, 1.1225], [0.9747, 1.1225, 0]]
    assert np.allclose(d, expected_d, atol=5e-5)
    assert np.allclose(d_tilde, expected_d_tilde, atol=5e-5)


def _returns_with_exact_correlation(corr: np.ndarray, vols: np.ndarray, t: int = 50) -> np.ndarray:
    """Returns whose sample correlation is exactly ``corr`` (whitened noise times a Cholesky factor)."""
    z = np.random.default_rng(0).standard_normal((t, len(vols)))
    z -= z.mean(axis=0)
    z = z @ np.linalg.inv(np.linalg.cholesky(np.cov(z, rowvar=False))).T  # sample covariance = I
    return (z @ np.linalg.cholesky(corr).T) * vols


def test_hrp_clustering_and_order_match_paper_examples_3_to_6() -> None:
    # p. 6: items 1 and 2 merge first (d~ = 0.5659), then item 3 joins them (0.9747). The quasi-diagonal
    # order of the paper's getQuasiDiag on that linkage is [3, 1, 2] (0-based [2, 0, 1]).
    corr = np.array([[1.0, 0.7, 0.2], [0.7, 1.0, -0.2], [0.2, -0.2, 1.0]])
    r = _returns_with_exact_correlation(corr, np.array([0.1, 0.2, 0.15]))
    res = ExecutionEngine.optimize_hierarchical_risk_parity(["1", "2", "3"], r)
    assert res.ordered_indices == [2, 0, 1]
    # Recursive bisection, worked by hand: [3] against [1, 2]; inside [1, 2] the inverse-variance split.
    v = np.cov(r, rowvar=False)
    ivp = (1 / np.diag(v)[[0, 1]]) / (1 / np.diag(v)[[0, 1]]).sum()
    v12 = ivp @ v[np.ix_([0, 1], [0, 1])] @ ivp
    alpha = 1 - v[2, 2] / (v[2, 2] + v12)
    expected = [(1 - alpha) * ivp[0], (1 - alpha) * ivp[1], alpha]
    assert np.allclose(res.weights, expected, rtol=1e-12)


def _paper_simulated_data() -> pd.DataFrame:
    """The paper's generateData (appendix A.3) with its seeds and main() parameters.

    The paper's code is Python 2: ``random.randint(0, size0 - 1)`` drew int(random() * size0) there, so
    that draw is written out (Python 3's randint uses a different algorithm for the same seed).
    NumPy's legacy ``np.random.seed`` stream is unchanged across versions.
    """
    n_obs, size0, size1, sigma1 = 10000, 5, 5, 0.25
    np.random.seed(seed=12345)
    py_random = random.Random(12345)
    x = np.random.normal(0, 1, size=(n_obs, size0))
    cols = [int(py_random.random() * size0) for _ in range(size1)]
    y = x[:, cols] + np.random.normal(0, sigma1, size=(n_obs, len(cols)))
    np.random.seed(None)
    return pd.DataFrame(np.append(x, y, axis=1), columns=range(1, 11))


# Exhibit 7, "A comparison of three allocations", in percent, assets 1-10.
_EXHIBIT_7_HRP = [7.00, 7.59, 10.84, 19.03, 9.72, 10.19, 6.62, 9.10, 7.12, 12.79]
_EXHIBIT_7_IVP = [10.36, 10.28, 10.36, 10.25, 10.31, 9.74, 9.80, 9.65, 9.64, 9.61]


def test_hrp_reproduces_paper_exhibit_7() -> None:
    data = _paper_simulated_data()
    cov = data.cov().to_numpy()
    # The simulated data are the paper's: condition number 150.9324 (p. 9) and the IVP column of Exhibit 7.
    assert np.linalg.cond(cov) == pytest.approx(150.9324, abs=5e-5)
    ivp = (1 / np.diag(cov)) / (1 / np.diag(cov)).sum()
    assert np.allclose(100 * ivp, _EXHIBIT_7_IVP, atol=0.005)

    res = ExecutionEngine.optimize_hierarchical_risk_parity([str(c) for c in data.columns], data.to_numpy())
    # Weights are printed to 0.01 percentage points: every one agrees to the printed precision.
    assert np.allclose(100 * np.array(res.weights), _EXHIBIT_7_HRP, atol=0.005)
    assert sum(res.weights) == pytest.approx(1.0, abs=1e-12)
    w = np.array(res.weights)
    assert np.sqrt(w @ cov @ w) == pytest.approx(0.4640, abs=5e-5)  # sigma_HRP, p. 9
    assert 100 * np.sort(w)[-5:].sum() == pytest.approx(62.57, abs=0.005)  # top-5 holdings, p. 9


def test_hrp_two_assets_is_inverse_variance() -> None:
    # One bisection of two single-asset clusters: alpha = 1 - v1 / (v1 + v2) = v2 / (v1 + v2).
    rng = np.random.default_rng(1)
    r = rng.standard_normal((200, 2)) * [0.01, 0.03]
    v = np.var(r, axis=0, ddof=1)
    res = ExecutionEngine.optimize_hierarchical_risk_parity(["a", "b"], r)
    assert res.weights == pytest.approx([v[1] / v.sum(), v[0] / v.sum()], rel=1e-12)


@pytest.mark.parametrize(("returns", "match"), [
    ([[0.01, 0.02, 0.03]], "at least two periods"),
    ([[0.01, 0.02], [0.02, 0.01]], "one column per asset"),
    ([[0.01, float("nan"), 0.0], [0.02, 0.01, 0.0]], "finite"),
    ([[0.01, 0.02, 0.0], [0.02, 0.01, 0.0]], "zero variance"),
])
def test_hrp_rejects_invalid_inputs(returns: list[list[float]], match: str) -> None:
    with pytest.raises(ValueError, match=match):
        ExecutionEngine.optimize_hierarchical_risk_parity(["a", "b", "c"], returns)


# --------------------------------------------------------------------------------------------------
# Black-Litterman: Idzorek (2004) and He and Litterman (1999)
# --------------------------------------------------------------------------------------------------

_IDZOREK_ASSETS = ["US Bonds", "Int'l Bonds", "US Large Growth", "US Large Value", "US Small Growth",
                   "US Small Value", "Int'l Dev. Equity", "Int'l Emerg. Equity"]
# Table 5: covariance matrix of excess returns.
_IDZOREK_SIGMA = np.array([
    [0.001005, 0.001328, -0.000579, -0.000675, 0.000121, 0.000128, -0.000445, -0.000437],
    [0.001328, 0.007277, -0.001307, -0.000610, -0.002237, -0.000989, 0.001442, -0.001535],
    [-0.000579, -0.001307, 0.059852, 0.027588, 0.063497, 0.023036, 0.032967, 0.048039],
    [-0.000675, -0.000610, 0.027588, 0.029609, 0.026572, 0.021465, 0.020697, 0.029854],
    [0.000121, -0.002237, 0.063497, 0.026572, 0.102488, 0.042744, 0.039943, 0.065994],
    [0.000128, -0.000989, 0.023036, 0.021465, 0.042744, 0.032056, 0.019881, 0.032235],
    [-0.000445, 0.001442, 0.032967, 0.020697, 0.039943, 0.019881, 0.028355, 0.035064],
    [-0.000437, -0.001535, 0.048039, 0.029854, 0.065994, 0.032235, 0.035064, 0.079958],
])
# Table 2: market capitalisation weights (sum to 100.00%).
_IDZOREK_W_MKT = np.array([19.34, 26.13, 12.09, 12.09, 1.34, 1.34, 24.18, 3.49]) / 100
# Views (p. 7): Int'l Dev. Equity returns 5.25%; Int'l Bonds beat US Bonds by 0.25%; US growth beats
# US value by 2%, market-capitalisation weighted within each side (p. 13: 0.9 large, 0.1 small).
_IDZOREK_P = np.array([
    [0, 0, 0, 0, 0, 0, 1, 0],
    [-1, 1, 0, 0, 0, 0, 0, 0],
    [0, 0, 0.9, -0.9, 0.1, -0.1, 0, 0],
])
_IDZOREK_Q = np.array([0.0525, 0.0025, 0.02])
_IDZOREK_TAU = 0.025  # p. 15
# Risk aversion: the market risk premium (3%, Table 1 note) over the market portfolio's variance;
# Idzorek reports "approximately 3.07".
_IDZOREK_DELTA = 0.03 / float(_IDZOREK_W_MKT @ _IDZOREK_SIGMA @ _IDZOREK_W_MKT)


def _idzorek() -> object:
    omega_diag = _IDZOREK_TAU * np.diag(_IDZOREK_P @ _IDZOREK_SIGMA @ _IDZOREK_P.T)  # Formula 8
    return ExecutionEngine.optimize_black_litterman(
        assets=_IDZOREK_ASSETS, covariance_matrix=_IDZOREK_SIGMA.tolist(),
        market_prior_weights=_IDZOREK_W_MKT.tolist(), views_matrix=_IDZOREK_P.tolist(),
        views_returns=_IDZOREK_Q.tolist(), views_confidence_std=np.sqrt(omega_diag).tolist(),
        risk_aversion=_IDZOREK_DELTA, tau=_IDZOREK_TAU,
    )


def test_idzorek_view_variances_and_omega() -> None:
    # Table 4: variances of the view portfolios, 2.836%, 0.563%, 3.462%; Formula 8: Omega diagonal
    # 0.000709, 0.000141, 0.000866. The third differs from 3.462% by 0.001 points because the printed
    # covariance is rounded to six decimals.
    view_var = np.diag(_IDZOREK_P @ _IDZOREK_SIGMA @ _IDZOREK_P.T)
    assert np.allclose(100 * view_var, [2.836, 0.563, 3.462], atol=0.0015)
    assert np.allclose(_IDZOREK_TAU * view_var, [0.000709, 0.000141, 0.000866], atol=5e-7)


def test_black_litterman_reproduces_idzorek_table_6() -> None:
    res = _idzorek()
    # Table 1, implied equilibrium returns Pi (percent, two decimals).
    pi_printed = [0.08, 0.67, 6.41, 4.08, 7.43, 3.70, 4.80, 6.60]
    assert np.allclose(100 * np.array(res.implied_prior_returns), pi_printed, atol=0.01)
    # Table 6, new combined return vector E[R].
    er_printed = [0.07, 0.50, 6.50, 4.32, 7.59, 3.94, 4.93, 6.84]
    assert np.allclose(100 * np.array(res.expected_returns), er_printed, atol=0.01)
    # Table 6, new weights w^ = (delta Sigma)^-1 E[R] (unconstrained; they sum to 103.63%).
    w_printed = [29.88, 15.59, 9.35, 14.82, 1.04, 1.65, 27.81, 3.49]
    assert np.allclose(100 * np.array(res.unconstrained_weights), w_printed, atol=0.01)
    assert 100 * sum(res.unconstrained_weights) == pytest.approx(103.63, abs=0.01)


def test_black_litterman_reproduces_he_litterman_equilibrium_returns() -> None:
    # He and Litterman (1999), Table 1 (volatilities, weights, equilibrium returns, percent) and
    # Table 2 (correlations), p. 16; delta = 2.5 (footnote 3).
    vol = np.array([16.0, 20.3, 24.8, 27.1, 21.0, 20.0, 18.7]) / 100
    lower = [[0.488], [0.478, 0.664], [0.515, 0.655, 0.861], [0.439, 0.310, 0.355, 0.354],
             [0.512, 0.608, 0.783, 0.777, 0.405], [0.491, 0.779, 0.668, 0.653, 0.306, 0.652]]
    corr = np.eye(7)
    for i, row in enumerate(lower, start=1):
        for j, rho in enumerate(row):
            corr[i, j] = corr[j, i] = rho
    sigma = np.outer(vol, vol) * corr
    w_eq = np.array([1.6, 2.2, 5.2, 5.5, 11.6, 12.4, 61.5]) / 100
    res = ExecutionEngine.optimize_black_litterman(
        assets=["Australia", "Canada", "France", "Germany", "Japan", "UK", "USA"],
        covariance_matrix=sigma.tolist(), market_prior_weights=w_eq.tolist(),
        views_matrix=[[0, 0, 0, 1, 0, 0, 0]], views_returns=[0.09], views_confidence_std=[1.0],
        risk_aversion=2.5,
    )
    assert np.allclose(100 * np.array(res.implied_prior_returns), [3.9, 6.9, 8.4, 9.0, 4.3, 6.8, 7.6], atol=0.05)


def test_black_litterman_posterior_agrees_with_pyportfolioopt() -> None:
    from pypfopt.black_litterman import BlackLittermanModel

    res = _idzorek()
    omega = np.diag(_IDZOREK_TAU * np.diag(_IDZOREK_P @ _IDZOREK_SIGMA @ _IDZOREK_P.T))
    bl = BlackLittermanModel(pd.DataFrame(_IDZOREK_SIGMA), pi=np.array(res.implied_prior_returns),
                             P=_IDZOREK_P, Q=_IDZOREK_Q, omega=omega, tau=_IDZOREK_TAU)
    assert np.allclose(res.expected_returns, bl.bl_returns().to_numpy(), rtol=0, atol=1e-14)


def test_black_litterman_long_only_weights_agree_with_pyportfolioopt() -> None:
    # Idzorek's unconstrained weights sum to 103.63%; the engine's weights add the budget and long-only
    # constraints. PyPortfolioOpt solves the same problem with its own formulation.
    from pypfopt import EfficientFrontier

    res = _idzorek()
    ef = EfficientFrontier(pd.Series(res.expected_returns), pd.DataFrame(_IDZOREK_SIGMA), weight_bounds=(0, 1))
    ref = np.array(list(ef.max_quadratic_utility(risk_aversion=_IDZOREK_DELTA).values()))
    assert np.allclose(res.optimal_weights, ref, atol=1e-5)
