# Market timing (`core/market_timing.py`)

Added 2026-12-25. Tests: `tests/reference/test_market_timing_reference.py` (39 tests) and
`tests/test_market_timing.py` (input checks); running the reference file as a script prints the worst errors
below. Conventions are in the module docstring: per-period excess returns in decimals, down markets x ≤ 0,
forecasts 1 for "the market beats the riskless asset", HC1 standard errors by default with t p-values on
n − 3 degrees of freedom.

| Check | Reference | Measured | Status |
| :--- | :--- | :--- | :--- |
| Nonparametric test: critical numbers of correct down forecasts at 99 per cent, one tail, 27 designs (N = 50, 100, 200) | Henriksson and Merton (1981), Tables II.1-II.3, "True Distribution"; the lowest x whose tail does not exceed 1 − c (footnote 6) | all 27 equal; the printed totals of correct forecasts and p₁ + p₂ also agree, which confirms the reading of n₂ (down forecasts in up markets) | pass |
| the same tables' normal-approximation columns | mean nN₁/N (eq. 10a) and the hypergeometric variance nN₁N₂(N − n)/(N²(N − 1)), with a continuity correction of ½ | 22 of 27 equal; the five rows with N = 200 and N₁ or n = 100 are printed one higher, unexplained | engine right, five table entries unexplained |
| the variance as printed | eq. (10b) has n₁ where the hypergeometric variance has n | read literally, it makes the variance depend on the outcome and reproduces none of the 27 normal-approximation entries, so the engine uses n; a slip in the source | engine right, source wrong |
| p-values on 300 seeded designs (N from 8 to 399, exact zeros in the market) | the hypergeometric tails of eq. (6) summed in exact integer arithmetic | worst relative error 1.2e-15 (one- and two-sided) | pass |
| exact boundary | N = 5, N₁ = 2, n = 2: P(n₁ = 2) = 1/10 exactly; in floats 1 − 0.9 is 0.09999999999999998 | the tail equal to 1 − c counts as rejecting (footnote 6), confidence read as the decimal 9/10 | pass |
| "stopped clock" and perfect forecaster | the paper, pp. 18-19: always forecasting up has p₁ + p₂ = 1 whatever the hit rate | always up with 80 per cent up markets: p₁ + p₂ = 1, p-value 1; perfect: p₁ + p₂ = 2, p-value 1/C(50, 10) | pass |
| size under no skill | forecasts independent of the market, 2,000 samples of 60 periods | rejection rate at 1 per cent within the binomial bound of 1 per cent (the conditional test is exact) | pass |
| Regressions: coefficients, standard errors (nonrobust, HC0-HC3), t and p-values, R², both models, 6 seeded samples of 24 to 60 periods | OLS and the HC0-HC3 definitions (as statsmodels documents them) in exact rational arithmetic on the binary value of each input; t distribution from SciPy | worst relative error: coefficients 2.4e-12, variances 4.6e-14, p-values 5.9e-14 | pass |
| Henriksson-Merton down-market beta | the paper's equivalent regression on min(0, x) and max(0, x) (second eq. 25, eq. 26) | β₁ − β₂ and β₁ equal the two coefficients, exact OLS, 1e-9 | pass |
| a simulated timer, 400,000 periods: η₁ = 0.5, η₂ = 1.2, p₁ = 0.7, p₂ = 0.6, λ = 0.001 | eqs. (22)-(24): β₁ = 0.92, β₂ = 0.21, α = λ; eq. (26a): down beta 0.71 | each estimate within 4 standard errors (each below 0.005); the observed forecasts give p₁ and p₂ within 0.005 | pass |
| a simulated Treynor-Mazuy timer: β(t) = 0.9 + 4 (x + noise) | E[r_p ∣ x] = λ + 0.9x + 4x² exactly, so γ → 4 | within 4 standard errors (below 0.05) | pass |
| no timing, 400 samples of 120 months, both regressions | nominal 5 per cent two-sided | rejection rates between 2 and 9 per cent | pass |

Eight deliberate mutations (the put term on max(0, x); down markets x < 0; the upper tail off by one; a
strict inequality in the critical value; x·|x| for x² in Treynor-Mazuy; the one-sided p-value from the normal
distribution; the down-market beta as β₁ + β₂; the variance without the factor N − n) each make a test fail.

**Fixed (2026-12-29).** With a single down month the put term fits that month exactly, so its residual is zero and
the default HC1 standard error of β₂ was far too small: on 500 samples of 36 months with β₂ = 0 the two-sided test
rejected at 5 per cent in 42.8 per cent. Every robust type now raises `ValueError` naming the observation.

HAC (Newey-West) standard errors were added on 2026-12-29 (`cov_type="HAC"`, `hac_lags`), with the conventions of
[the regression engine](regression.md); both regressions agree with the formula in exact arithmetic
(`tests/reference/test_regression_reference.py`).

Not covered: the unconditional hit-rate (binomial) test of eq. (11), which the paper shows rejects a stopped
clock when up markets were frequent; multi-factor benchmarks
and conditional (time-varying) versions; fees (returns should be gross of fees, or alpha is lowered by the
fee rate, footnote 9). Exact critical values are limited to 5,000 periods (about a second at the limit); the
p-values have no such limit.

References: Henriksson, R. D. and Merton, R. C. (1981), "On market timing and investment performance part II:
statistical procedures for evaluating forecasting skills", MIT Sloan School of Management working paper
1202-81, April 1981, read as the scan contributed by MIT Libraries to the Internet Archive (item
`onmarkettimingin00henr`, read 2026-12-25); published in *Journal of Business* 54(4), 513-533 (RePEc
`ucp:jnlbus:v:54:y:1981:i:4:p:513-33`). Treynor, J. and Mazuy, F. (1966), "Can mutual funds outguess the
market?", *Harvard Business Review* 44 (July-August), 131-136, as Henriksson and Merton cite it: not read (the
HBR archive is not open); the quadratic specification is taken from Henriksson and Merton's description ("add a
quadratic term to (1)", p. 4) and checked on a simulated timer whose conditional expectation is exactly
quadratic.
