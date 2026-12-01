"""
Trading Microstructure, Optimal Execution, and Portfolio Optimization Engine.

Implements:
1. Limit Order Book (LOB) metrics: Microprice, Spread, and Order Flow Imbalance (OFI).
2. The Almgren-Chriss (2000) optimal liquidation trajectory framework.
3. Black-Litterman asset allocation combining market equilibrium priors with agent views.
4. Hierarchical Risk Parity (HRP) using tree clustering without matrix inversion.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

import cvxpy as cp
import numpy as np
from scipy.cluster.hierarchy import leaves_list, linkage
from scipy.spatial.distance import pdist, squareform

from lilavati.schemas.execution import (
    AlmgrenChrissResult,
    BlackLittermanResult,
    HRPAllocationResult,
    LOBMetrics,
)


class ExecutionEngine:
    """Deterministic analytics for execution scheduling, microstructure, and portfolio optimization."""

    @staticmethod
    def analyze_lob_snapshot(
        best_bid: float,
        best_ask: float,
        bid_size: float,
        ask_size: float,
        prev_bid_size: float | None = None,
        prev_ask_size: float | None = None,
        *,
        prev_best_bid: float | None = None,
        prev_best_ask: float | None = None,
    ) -> LOBMetrics:
        """
        Top-of-book metrics from a level-1 quote (prices in one currency per share, sizes in shares).

        * spread = ask - bid; mid price M = (bid + ask) / 2.
        * queue imbalance I = bid_size / (bid_size + ask_size).
        * ``micro_price`` is the size-weighted mid price M^w = I * ask + (1 - I) * bid, which Stoikov
          (2018, Quantitative Finance 18(12), 1959-1966) calls the *weighted mid-price* (after Gatheral
          and Oomen). It is not Stoikov's micro-price, the limit of expected future mid prices, which
          needs a model of the imbalance dynamics estimated from data.
        * ``order_flow_imbalance`` is the contribution e_n of one quote update in Cont, Kukanov and
          Stoikov (2014, Journal of Financial Econometrics 12(1), 47-88; arXiv:1011.6402, section 2.1):
          e_n = 1{B_n >= B_{n-1}} q^B_n - 1{B_n <= B_{n-1}} q^B_{n-1}
                - 1{A_n <= A_{n-1}} q^A_n + 1{A_n >= A_{n-1}} q^A_{n-1},
          in shares. The OFI over an interval is the sum of e_n over its quote updates. With unchanged
          prices this is (q^B_n - q^B_{n-1}) - (q^A_n - q^A_{n-1}); when the bid rises it is the new bid
          size, when it falls minus the old one (and the reverse on the ask side).

        The previous quote is given in full (both prices and both sizes) or not at all; with none,
        ``order_flow_imbalance`` is 0.0. Raises ``ValueError`` for a crossed or locked book, a non-positive
        price or size, non-finite inputs, or a partial previous quote.
        """
        current = (best_bid, best_ask, bid_size, ask_size)
        previous = (prev_best_bid, prev_best_ask, prev_bid_size, prev_ask_size)
        given = [v is not None for v in previous]
        if any(given) and not all(given):
            raise ValueError(
                "Give the previous quote in full (prev_best_bid, prev_best_ask, prev_bid_size, prev_ask_size) "
                "or not at all: the order-flow imbalance depends on how the prices moved (Cont, Kukanov and "
                "Stoikov 2014)."
            )
        values = [float(v) for v in current + previous if v is not None]
        if not all(math.isfinite(v) for v in values):
            raise ValueError("Prices and sizes must be finite numbers.")
        if any(v <= 0.0 for v in values):
            raise ValueError("Prices and sizes must be positive.")
        if best_bid >= best_ask:
            raise ValueError(
                f"Crossed or locked book: best_bid ({best_bid}) >= best_ask ({best_ask})"
            )
        if prev_best_bid is not None and prev_best_ask is not None and prev_best_bid >= prev_best_ask:
            raise ValueError(
                f"Crossed or locked previous book: prev_best_bid ({prev_best_bid}) >= prev_best_ask ({prev_best_ask})"
            )

        spread = best_ask - best_bid
        mid_price = (best_ask + best_bid) / 2.0
        imbalance = bid_size / (bid_size + ask_size)
        weighted_mid = (bid_size * best_ask + ask_size * best_bid) / (bid_size + ask_size)

        ofi = 0.0
        if all(given):
            assert prev_best_bid is not None and prev_best_ask is not None
            assert prev_bid_size is not None and prev_ask_size is not None
            ofi = (
                (bid_size if best_bid >= prev_best_bid else 0.0)
                - (prev_bid_size if best_bid <= prev_best_bid else 0.0)
                - (ask_size if best_ask <= prev_best_ask else 0.0)
                + (prev_ask_size if best_ask >= prev_best_ask else 0.0)
            )

        return LOBMetrics(
            best_bid=float(best_bid),
            best_ask=float(best_ask),
            bid_size=float(bid_size),
            ask_size=float(ask_size),
            spread=float(spread),
            mid_price=float(mid_price),
            queue_imbalance=float(imbalance),
            micro_price=float(weighted_mid),
            order_flow_imbalance=float(ofi),
        )

    @staticmethod
    def compute_almgren_chriss_schedule(
        total_shares: float,
        time_horizon_hours: float,
        n_intervals: int,
        daily_volatility: float,
        *,
        arrival_price: float,
        permanent_impact_gamma: float = 2.5e-7,
        temporary_impact_eta: float = 2.5e-6,
        risk_aversion_lambda: float = 1e-6,
        hours_per_day: float = 6.5,
        fixed_cost_epsilon: float = 0.0,
    ) -> AlmgrenChrissResult:
        """
        Discrete-time Almgren-Chriss optimal liquidation trajectory.

        Reference: Almgren, R. and Chriss, N. (2000), "Optimal Execution of Portfolio
        Transactions", Journal of Risk 3(2), 5-39. Equation numbers below are from the
        December 2000 version of the paper.

        Units follow the paper (Table 1), with the trading day as the time unit:

        * ``daily_volatility`` is a fraction (e.g. 0.019). It is converted to price units,
          sigma = daily_volatility * arrival_price, in ($/share)/day^(1/2).
        * ``permanent_impact_gamma`` is in $/share^2.
        * ``temporary_impact_eta`` is in ($/share)/(share/day).
        * ``fixed_cost_epsilon`` is in $/share (e.g. half the bid-ask spread).
        * ``risk_aversion_lambda`` is in 1/$.
        * ``time_horizon_hours`` is converted to days with ``hours_per_day``.

        With tau = T/N and eta_tilde = eta - gamma*tau/2 (eq. 8), kappa solves
        (2/tau^2)(cosh(kappa*tau) - 1) = lambda*sigma^2/eta_tilde (eq. 16), and the holdings are
        x_j = sinh(kappa(T - t_j)) / sinh(kappa*T) * X (eq. 17).

        The returned cost and variance are evaluated on the trajectory:
        E = gamma*X^2/2 + epsilon*sum|n_k| + (eta_tilde/tau)*sum n_k^2 (eq. 8) and
        V = sigma^2 * sum tau*x_k^2 (eq. 5), both in dollars (V in $^2).
        """
        if n_intervals < 1:
            raise ValueError("n_intervals must be at least 1.")
        if time_horizon_hours <= 0.0 or hours_per_day <= 0.0:
            raise ValueError("time_horizon_hours and hours_per_day must be positive.")
        if arrival_price <= 0.0:
            raise ValueError("arrival_price must be positive.")
        if daily_volatility < 0.0:
            raise ValueError("daily_volatility must be non-negative.")
        if risk_aversion_lambda < 0.0:
            raise ValueError("risk_aversion_lambda must be non-negative.")
        if temporary_impact_eta <= 0.0:
            raise ValueError("temporary_impact_eta must be positive.")

        x0 = float(total_shares)
        n = int(n_intervals)
        t_days = time_horizon_hours / hours_per_day
        tau = t_days / n

        sigma = daily_volatility * arrival_price  # ($/share)/day^(1/2)
        sigma2 = sigma * sigma
        gamma = permanent_impact_gamma
        eta = temporary_impact_eta
        lam = risk_aversion_lambda

        eta_tilde = eta - 0.5 * gamma * tau
        if eta_tilde <= 0.0:
            raise ValueError(
                f"eta_tilde = eta - gamma*tau/2 = {eta_tilde:.6g} <= 0: the expected cost is not "
                "strictly convex (Almgren-Chriss 2000, eq. 8). Use more intervals or a smaller "
                "permanent impact gamma."
            )

        # (2/tau^2)(cosh(kappa*tau) - 1) = kappa_tilde^2. Since cosh(y) - 1 = 2 sinh^2(y/2),
        # kappa = (2/tau) * asinh(kappa_tilde*tau/2), which is accurate for small and large kappa.
        kappa_tilde = math.sqrt(lam * sigma2 / eta_tilde)
        kappa = (2.0 / tau) * math.asinh(0.5 * kappa_tilde * tau)

        # x_j / X = sinh(kappa(T - t_j)) / sinh(kappa T), evaluated without overflow as
        # exp(-kappa t_j) * (1 - exp(-2 kappa (T - t_j))) / (1 - exp(-2 kappa T)).
        trajectory: list[float] = [x0]
        if kappa * t_days == 0.0:
            # lambda = 0 (or sigma = 0): the limit kappa -> 0 is the linear (TWAP) schedule.
            trajectory.extend(x0 * (n - j) / n for j in range(1, n + 1))
        else:
            denom = -math.expm1(-2.0 * kappa * t_days)
            for j in range(1, n + 1):
                t_j = j * tau
                t_rem = (n - j) * tau
                ratio = math.exp(-kappa * t_j) * (-math.expm1(-2.0 * kappa * t_rem)) / denom
                trajectory.append(x0 * ratio)
        trajectory[-1] = 0.0

        trade_sizes = [trajectory[j - 1] - trajectory[j] for j in range(1, n + 1)]

        expected_cost = (
            0.5 * gamma * x0 * x0
            + fixed_cost_epsilon * sum(abs(nk) for nk in trade_sizes)
            + (eta_tilde / tau) * sum(nk * nk for nk in trade_sizes)
        )
        variance = sigma2 * tau * sum(xk * xk for xk in trajectory[1:])

        half_life_hours = hours_per_day / kappa if kappa > 0.0 else float("inf")

        return AlmgrenChrissResult(
            total_shares=total_shares,
            time_horizon_hours=time_horizon_hours,
            n_intervals=n_intervals,
            trading_trajectory=trajectory,
            trade_sizes=trade_sizes,
            expected_shortfall=float(expected_cost),
            shortfall_variance=float(variance),
            half_life_hours=float(half_life_hours),
        )

    @staticmethod
    def optimize_black_litterman(
        assets: list[str],
        covariance_matrix: Sequence[Sequence[float]],
        market_prior_weights: Sequence[float],
        views_matrix: Sequence[Sequence[float]],
        views_returns: Sequence[float],
        views_confidence_std: Sequence[float],
        risk_aversion: float = 2.5,
        tau: float = 0.05,
    ) -> BlackLittermanResult:
        """
        Black-Litterman posterior returns (Black and Litterman 1992; He and Litterman 1999) and weights.

        Pi = delta * Sigma * w_mkt (reverse optimisation), Omega = diag(views_confidence_std^2), and
        E[R] = [(tau Sigma)^-1 + P' Omega^-1 P]^-1 [(tau Sigma)^-1 Pi + P' Omega^-1 Q].
        Returns are decimals per period of the covariance (e.g. annual excess returns).

        Two weight vectors are returned:

        * ``unconstrained_weights`` = (delta Sigma)^-1 E[R], the unconstrained mean-variance optimum used in
          He and Litterman (1999) and Idzorek (2004); it need not sum to one (103.63% in Idzorek's example).
        * ``optimal_weights`` maximise w'E[R] - 0.5 * delta * w' Sigma w, long-only and summing to 1, solved
          with CVXPY (Diamond and Boyd, 2016) and the Clarabel solver (Goulart and Chen, 2024).

        To reproduce He and Litterman's or Idzorek's calibration, pass views_confidence_std =
        sqrt(tau * diag(P Sigma P')). The posterior reproduces Idzorek's worked example (Table 6) to the
        printed precision (``tests/reference/test_portfolio_reference.py``).

        Raises ``ValueError`` for inconsistent shapes, non-finite values, a covariance that is not symmetric
        positive definite (tau * Sigma is inverted), market weights that are negative or do not sum to 1, a
        non-positive view standard deviation, tau or risk aversion; raises ``RuntimeError`` when the solver
        does not report an optimal solution.
        """
        n = len(assets)
        sigma = np.asarray(covariance_matrix, dtype=np.float64)
        w_mkt = np.asarray(market_prior_weights, dtype=np.float64)
        p = np.asarray(views_matrix, dtype=np.float64)
        q = np.asarray(views_returns, dtype=np.float64)
        view_std = np.asarray(views_confidence_std, dtype=np.float64)
        k = p.shape[0] if p.ndim == 2 else -1
        if (n == 0 or sigma.shape != (n, n) or w_mkt.shape != (n,) or p.ndim != 2 or p.shape[1] != n
                or q.shape != (k,) or view_std.shape != (k,)):
            raise ValueError(
                f"Shapes must agree: {n} assets need an {n}x{n} covariance and {n} market weights; "
                f"views_matrix must be k x {n} with k views_returns and k views_confidence_std "
                f"(got covariance {sigma.shape}, weights {w_mkt.shape}, views {p.shape}, returns {q.shape}, "
                f"std {view_std.shape})."
            )
        if not all(np.all(np.isfinite(a)) for a in (sigma, w_mkt, p, q, view_std)):
            raise ValueError("All inputs must be finite numbers.")
        if not np.allclose(sigma, sigma.T, rtol=0.0, atol=1e-12):
            raise ValueError("covariance_matrix must be symmetric.")
        try:
            np.linalg.cholesky(sigma)
        except np.linalg.LinAlgError:
            raise ValueError("covariance_matrix must be positive definite (tau * Sigma is inverted).") from None
        if np.any(w_mkt < 0) or abs(float(w_mkt.sum()) - 1.0) > 1e-9:
            raise ValueError(f"market_prior_weights must be non-negative and sum to 1 (sum {w_mkt.sum():.12g}).")
        if np.any(view_std <= 0):
            raise ValueError("views_confidence_std must be positive (Omega is inverted).")
        if risk_aversion <= 0 or tau <= 0:
            raise ValueError("risk_aversion and tau must be positive.")
        omega = np.diag(view_std**2)

        # 1. Reverse-engineer implied equilibrium returns (Pi = delta * Sigma * w_mkt)
        pi = risk_aversion * (sigma @ w_mkt)

        # 2. Black-Litterman posterior return calculation
        tau_sigma_inv = np.linalg.inv(tau * sigma)
        omega_inv = np.linalg.inv(omega)

        post_cov_inv = tau_sigma_inv + p.T @ omega_inv @ p
        post_cov = np.linalg.inv(post_cov_inv)
        post_er = post_cov @ (tau_sigma_inv @ pi + p.T @ omega_inv @ q)

        # 3. Solve for constrained optimal weights (Long-only, sum to 1.0) using CVXPY
        w_var = cp.Variable(n)
        port_ret = post_er.T @ w_var
        port_risk = cp.quad_form(w_var, sigma)  # type: ignore[attr-defined]
        objective = cp.Maximize(port_ret - 0.5 * risk_aversion * port_risk)
        constraints = [cp.sum(w_var) == 1.0, w_var >= 0.0]  # type: ignore[attr-defined]

        problem = cp.Problem(objective, constraints)
        # Clarabel (interior point; a required CVXPY dependency) is named explicitly: left to choose,
        # CVXPY picks among the installed solvers (here OSQP), so weights could differ by environment.
        problem.solve(solver=cp.CLARABEL)  # type: ignore[no-untyped-call]

        # A failed solve used to return equal weights as if they were the optimum.
        if problem.status != cp.OPTIMAL or w_var.value is None:
            raise RuntimeError(f"Black-Litterman weight optimisation did not solve (solver status {problem.status!r}).")
        raw = np.asarray(w_var.value, dtype=np.float64)
        if raw.min() < -1e-6:  # beyond solver tolerance, the long-only constraint was not met
            raise RuntimeError(f"Solver returned a negative weight ({raw.min():.3g}) despite the long-only constraint.")
        clipped = np.clip(raw, 0.0, None)  # remove solver-tolerance noise only
        optimal_weights = [float(w) for w in clipped / clipped.sum()]

        unconstrained = np.linalg.solve(risk_aversion * sigma, post_er)

        return BlackLittermanResult(
            assets=assets,
            market_prior_weights=[float(w) for w in w_mkt],
            optimal_weights=optimal_weights,
            unconstrained_weights=[float(w) for w in unconstrained],
            expected_returns=[float(r) for r in post_er],
            implied_prior_returns=[float(r) for r in pi],
            solver=str(problem.solver_stats.solver_name),
        )

    @staticmethod
    def hrp_distance_matrices(correlation: Sequence[Sequence[float]]) -> tuple[np.ndarray, np.ndarray]:
        """
        The two distance matrices of HRP's tree clustering (López de Prado 2016, Stage 1, Examples 1-2):
        d_ij = sqrt(0.5 * (1 - rho_ij)) and d~_ij, the Euclidean distance between columns i and j of d.
        """
        corr = np.asarray(correlation, dtype=np.float64)
        if corr.ndim != 2 or corr.shape[0] != corr.shape[1] or not np.all(np.isfinite(corr)):
            raise ValueError("correlation must be a finite square matrix.")
        dist = np.sqrt(np.clip(0.5 * (1.0 - corr), 0.0, 1.0))
        dist_tilde = squareform(pdist(dist.T, metric="euclidean"))
        return dist, dist_tilde

    @staticmethod
    def optimize_hierarchical_risk_parity(
        assets: list[str],
        returns_matrix: Sequence[Sequence[float]],
    ) -> HRPAllocationResult:
        """
        Hierarchical Risk Parity, as specified in López de Prado (2016), "Building Diversified
        Portfolios that Outperform Out of Sample", Journal of Portfolio Management 42(4), 59-69
        (SSRN 2708678, version of 23 May 2016; also *Advances in Financial Machine Learning*, ch. 16).

        ``returns_matrix`` has one row per period and one column per asset (returns as decimals).
        The covariance is the sample covariance (denominator T - 1) and the correlation is derived from it.

        1. Tree clustering: d_ij = sqrt(0.5 * (1 - rho_ij)); then the Euclidean distance between the
           columns of that matrix, d~_ij = sqrt(sum_n (d_ni - d_nj)^2) (the paper's "distance of
           distances", Examples 1-2); single linkage on d~.
        2. Quasi-diagonalisation: the dendrogram's leaf order.
        3. Recursive bisection: each list is split into its first int(len/2) items and the rest; each
           half's variance is that of its inverse-variance portfolio, V~ = w'Vw with
           w = diag(V)^-1 / tr(diag(V)^-1); the first half is scaled by alpha = 1 - V~1 / (V~1 + V~2)
           and the second by 1 - alpha.

        Reproduces the paper's numerical example (Exhibit 7) to the printed precision
        (``tests/reference/test_portfolio_reference.py``). Raises ``ValueError`` for a shape that does
        not match ``assets``, fewer than two periods, non-finite returns or an asset with zero variance.
        """
        r_arr = np.asarray(returns_matrix, dtype=np.float64)
        n = len(assets)
        if n == 0 or r_arr.ndim != 2 or r_arr.shape[1] != n:
            raise ValueError(
                f"returns_matrix must have one column per asset ({n}); got shape {r_arr.shape}."
            )
        if r_arr.shape[0] < 2:
            raise ValueError("returns_matrix needs at least two periods to estimate a covariance.")
        if not np.all(np.isfinite(r_arr)):
            raise ValueError("returns_matrix must contain finite numbers only.")
        cov = np.atleast_2d(np.cov(r_arr, rowvar=False))
        variances = np.diag(cov)
        if np.any(variances <= 0.0):
            zero = [assets[i] for i in np.flatnonzero(variances <= 0.0)]
            raise ValueError(f"Assets with zero variance have no correlation or inverse variance: {zero}.")
        if n == 1:
            return HRPAllocationResult(assets=assets, weights=[1.0], ordered_indices=[0])

        # Correlation from the covariance, made exactly symmetric with a unit diagonal so that the
        # distance matrix is a valid metric input (float noise used to make scipy reject it).
        sd = np.sqrt(variances)
        corr = cov / np.outer(sd, sd)
        corr = np.clip(0.5 * (corr + corr.T), -1.0, 1.0)
        np.fill_diagonal(corr, 1.0)

        # Stage 1: distance d, then the Euclidean distance between its columns (d~), single linkage.
        _, dist_tilde = ExecutionEngine.hrp_distance_matrices(corr)
        link = linkage(squareform(dist_tilde, checks=False), method="single")

        # Stage 2: quasi-diagonal order (leaves of the dendrogram, left child first).
        ordered_idx = [int(i) for i in leaves_list(link)]

        # Stage 3: recursive bisection with inverse-variance-portfolio cluster variances.
        def cluster_variance(items: list[int]) -> float:
            sub = cov[np.ix_(items, items)]
            ivp = 1.0 / np.diag(sub)
            ivp /= ivp.sum()
            return float(ivp @ sub @ ivp)

        weights = np.ones(n, dtype=np.float64)
        clusters = [ordered_idx]
        while clusters:
            clusters = [c[j:k] for c in clusters for j, k in ((0, len(c) // 2), (len(c) // 2, len(c)))
                        if len(c) > 1]
            for i in range(0, len(clusters), 2):
                c1, c2 = clusters[i], clusters[i + 1]
                v1, v2 = cluster_variance(c1), cluster_variance(c2)
                alpha = 1.0 - v1 / (v1 + v2)
                weights[c1] *= alpha
                weights[c2] *= 1.0 - alpha

        return HRPAllocationResult(
            assets=assets,
            weights=[float(w) for w in weights],
            ordered_indices=ordered_idx,
        )
