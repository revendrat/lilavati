# Validation: execution and portfolio (`core/execution.py`)

Every engine on this page is checked against its original source. Almgren-Chriss reproduces the
paper's discrete solution; hierarchical risk parity reproduces López de Prado's (2016) numerical example
weight for weight; Black-Litterman reproduces Idzorek's worked example and He and Litterman's
equilibrium returns; the order-book metrics follow Cont, Kukanov and Stoikov (2014) and Stoikov (2018),
which publish definitions but no numerical example. Audit of the last three completed 1 December 2026
(issues #14, #15, #16). Status of every engine: [validation status](status.md).

## Almgren-Chriss liquidation schedule

Reference: Almgren, R. and Chriss, N. (2000), "Optimal Execution of Portfolio Transactions",
*Journal of Risk* 3(2), 5–39 (equation numbers refer to the December 2000 version). Tests:
`tests/test_almgren_chriss.py`. The reference case is the paper's Section 3.4 / Table 1: X = 10⁶
shares, T = 5 days, N = 5, σ = 0.95 $/share/day^½ (0.3 annual on a $50 stock), γ = 2.5×10⁻⁷,
η = 2.5×10⁻⁶, ε = 0.0625, λ = 10⁻⁶.

| Check | Reference | Tolerance | Status |
| :--- | :--- | :--- | :--- |
| Optimal holdings, paper case and λ ∈ {10⁻⁸, 10⁻⁷, 2×10⁻⁶, 10⁻⁵} | independent least-squares solution of the paper's discrete problem (E + λV, eqs. 5 and 8), solved with NumPy without the closed form | rel 1e-9, abs 1e-6 shares | pass |
| κ for the paper case | Section 3.4: "κ ≈ 0.6/day, so κT ≈ 3" | ±0.02/day, ±0.1 | pass |
| Defining equation for κ | eq. 16: (2/τ²)(cosh κτ − 1) = λσ²/η̃ | rel 1e-12 | pass |
| Expected cost and variance of the optimal strategy | eq. 20 | rel 1e-10 | pass |
| λ = 0: linear schedule, its cost and variance | eqs. 10–11 | rel 1e-12 | pass |
| Small λ converges to TWAP | limit of eq. 17 | 1e-6 of the position | pass |
| More risk aversion front-loads the schedule | monotone in λ over eight values from 0 to 1 | strict | pass |
| Holdings start at X, end at 0, never increase; trades sum to X | boundary conditions, N ∈ {1, 2, 13, 390}, four λ | rel 1e-12 | pass |
| Non-convex case (η̃ = η − γτ/2 < 0) and invalid inputs | raise | n/a | pass |

Fixed in the audit (2026-11-19): a clipped sinh ratio made very risk-averse schedules hold every
share until the end (λ = 10⁶ returned the position unsold until the last interval); volatility was
used as a fraction where the paper needs price units; the continuous-time solution was replaced by
the discrete one with η̃ = η − γτ/2; a stray factor 0.5 in the variance was removed. `arrival_price`
became a required keyword so that the price-unit conversion cannot be skipped.

## Order-book snapshot

References: Cont, R., Kukanov, A. and Stoikov, S. (2014), "The Price Impact of Order Book Events",
*Journal of Financial Econometrics* 12(1), 47–88 (arXiv:1011.6402v3, section 2.1, p. 4); Stoikov, S.
(2018), "The micro-price: a high-frequency estimator of future prices", *Quantitative Finance* 18(12),
1959–1966, doi:10.1080/14697688.2018.1489139, with the author's slides "The Micro-Price" for the
definitions. Tests: `tests/reference/test_order_book_reference.py`.

| Check | Reference | Tolerance (measured) | Status |
| :--- | :--- | :--- | :--- |
| Order-flow imbalance e_n for all nine combinations of the bid and the ask moving down, staying or moving up | the paper's case rules (bid up: the new bid queue; unchanged: the change in the queue; down: minus the old queue; the ask side reversed), coded separately from the indicator formula | abs 1e-12 (exact) | **fixed** |
| Four worked updates, e.g. the bid ticks up with 120 shares, ask unchanged (100 shares fewer): e = 220 | the case rules by hand | exact | **fixed**: the old size-only proxy gave −280, the wrong sign |
| OFI over an interval is the sum of e_n and telescopes at unchanged prices | section 2.1 | abs 1e-12 | pass |
| Mid price, queue imbalance I = Q^b/(Q^b + Q^a), weighted mid I·P^a + (1 − I)·P^b (bid 32.17 × 9, ask 32.18 × 1: 32.179); equal queues give the mid | Stoikov (2018) definitions | rel 1e-15 | pass |
| A partial previous quote, a crossed current or previous book, a non-positive or non-finite price or size | n/a | n/a | raise `ValueError` |

Fixed in the audit: the order-flow imbalance ignored price moves. It was the change in bid size minus the
change in ask size, which is Cont, Kukanov and Stoikov's e_n only when both prices are unchanged; when the
bid ticked up it subtracted the old queue instead of counting the new one. The previous quote's prices are
now inputs (`prev_best_bid`, `prev_best_ask`), and a previous quote must be given in full. Naming:
`micro_price` is what Stoikov calls the *weighted mid-price*. His micro-price is the limit of expected
future mid prices given the imbalance and spread, estimated from data; it is not computed here. The field
keeps its name because published benchmark cases use it; its description says what it is.

## Black-Litterman

References: Idzorek, T. M. (2004), "A Step-by-Step Guide to the Black-Litterman Model", draft of 20 July
2004 (first draft 1 January 2002); He, G. and Litterman, R. (1999), "The Intuition Behind Black-Litterman
Model Portfolios", Goldman Sachs Investment Management Research. Cross-check: PyPortfolioOpt 1.6.0
(test-only dependency). Tests: `tests/reference/test_portfolio_reference.py`.

Idzorek's example: eight asset classes, covariance of excess returns (Table 5), market weights (Table 2),
δ = 3% / (w′Σw) (his "approximately 3.07"; 3.0658 from the printed inputs), τ = 0.025, three views
(international developed equity 5.25%; international bonds beat US bonds by 0.25%; US growth beats US
value by 2%, market-capitalisation weighted), Ω = diag(τ·p′Σp) (Formula 8). The engine takes Ω as view
standard deviations, so the test passes √(τ·p′Σp).

| Check | Reference | Tolerance | Measured | Status |
| :--- | :--- | :--- | ---: | :--- |
| Variances of the view portfolios, Ω | Idzorek Table 4 (2.836%, 0.563%, 3.462%) and Formula 8 (0.000709, 0.000141, 0.000866) | 0.0015 points; 5e-7 | 3.463% for view 3 (covariance printed to six decimals) | pass |
| Implied equilibrium returns Π = δΣw | Idzorek Table 1 (two decimals, %) | 0.01 points | 0.0053 | pass |
| Posterior returns E[R] | Idzorek Table 6 (two decimals, %) | 0.01 points | 0.0043 | pass |
| Unconstrained weights (δΣ)⁻¹E[R], summing to 103.63% | Idzorek Table 6 | 0.01 points | 0.0066 | pass |
| Equilibrium returns of seven equity markets (δ = 2.5) | He and Litterman Tables 1 and 2 (one decimal, %) | 0.05 points | all seven agree to the printed decimal | pass |
| Posterior returns | PyPortfolioOpt `BlackLittermanModel`, same Π, P, Q, Ω, τ | abs 1e-14 | 4e-17 | pass |
| Long-only, budget-constrained weights | PyPortfolioOpt `EfficientFrontier.max_quadratic_utility`, same μ and δ | abs 1e-5 | agree to 0.001 points | pass |
| Budget-constrained weights when no bound binds | closed form (Lagrangian) | abs 1e-6 | | pass (`tests/test_execution.py`) |
| Solver failure, invalid inputs | n/a | n/a | | raise (fixed 2026-11-25: equal weights were returned) |

The deviations are within one unit of the last printed digit, as expected from inputs printed to two
(weights) and six (covariance) decimals. He and Litterman print their posterior returns only as charts,
so their example checks Π only. New: the result also returns `unconstrained_weights`, the
(δΣ)⁻¹E[R] of both papers, next to the long-only weights; the MCP tool now takes τ (Idzorek uses 0.025,
the default is 0.05). Not done: Idzorek's user-specified confidence levels (his method for setting Ω).

## Hierarchical risk parity

Reference: López de Prado, M. (2016), "Building Diversified Portfolios that Outperform Out of Sample",
*Journal of Portfolio Management* 42(4), 59–69 (SSRN 2708678, version of 23 May 2016, whose page
numbers are used here). Tests: `tests/reference/test_portfolio_reference.py`.

| Check | Reference | Tolerance | Measured | Status |
| :--- | :--- | :--- | ---: | :--- |
| Distance d and the distance between its columns d̃ for the 3 × 3 example | p. 5, Examples 1 and 2 (four decimals) | 5e-5 | all 18 entries agree | **fixed** (d̃ was not used) |
| Linkage and quasi-diagonal order of that example: items 1 and 2 merge first, then 3; order [3, 1, 2] | p. 6, Examples 3–6; the paper's `getQuasiDiag` | exact | | pass |
| Recursive bisection on that example, by hand | Stage 3: V~ = w′Vw of the inverse-variance portfolio, α = 1 − V~₁/(V~₁ + V~₂) | rel 1e-12 | | **fixed** (the trace was used) |
| The paper's numerical example: 10 series, 10,000 observations, its seeds; condition number 150.9324, IVP column of Exhibit 7 | p. 9 and Exhibit 7 (data check) | 5e-5; 0.005 points | exact to the printed digits | pass |
| HRP weights of Exhibit 7 (all ten), σ_HRP = 0.4640, top five holdings 62.57% | Exhibit 7, p. 9 | 0.005 points; 5e-5 | 0.0041 points | **fixed** |
| Two assets: inverse-variance weights | Stage 3 with one bisection | rel 1e-12 | | pass |
| Fewer than two periods, a shape that does not match the assets, non-finite returns, a zero-variance asset | n/a | n/a | | raise `ValueError` |

The paper's data are regenerated with its own code (appendix A.3: `np.random.seed(12345)`,
`random.seed(12345)`, nObs 10,000, size0 = size1 = 5, σ₁ = 0.25). The code is Python 2, whose
`random.randint(0, 4)` drew `int(random() * 5)`; the test writes that draw out, because Python 3's
`randint` returns different values for the same seed. With it, the data, the condition number and all
ten inverse-variance weights match the paper to every printed digit, which also confirms the
regeneration.

Fixed in the audit (three bugs):

1. **Clustering input.** The code clustered on the condensed distance d; the paper clusters on d̃, the
   Euclidean distance between the columns of d (Stage 1, Example 2). PyPortfolioOpt 1.6.0 clusters on d,
   so it is not a reference for this step.
2. **Cluster variance.** The code weighted each bisection by the inverse of the trace of the cluster's
   covariance; the paper uses the variance of the cluster's inverse-variance portfolio.
3. **Crash on the paper's data.** `np.corrcoef` returned a correlation matrix that was symmetric only to
   float rounding, and SciPy rejected the distance matrix ("must be symmetric"): the old code raised
   `ValueError` on the paper's own example. The correlation is now derived from the covariance and made
   exactly symmetric.

Effect on the paper's example (old algorithm, with the symmetry fixed so that it runs): weights differ
from Exhibit 7 by up to 15.64 percentage points with both old choices; by 7.83 with the old clustering
and the paper's cluster variance; by 7.81 with the paper's clustering and the trace. Each choice alone
moves weights by several points. Source: the old algorithm re-run on the regenerated data
(`tests/reference/test_portfolio_reference.py::_paper_simulated_data`).

No library cross-check: PyPortfolioOpt 1.6.0's `HRPOpt.optimize` fails with the installed SciPy (it reads
the private `scipy.cluster.hierarchy._LINKAGE_METHODS`), and it clusters on d rather than d̃.
