# Validation: market risk (`core/risk.py`)

Added 2026-12-19. Tests: `tests/reference/test_risk_reference.py`; running it as a script prints the
figures quoted here. Conventions are in the module docstring: P&L with gains positive, VaR and ES as
losses, VaR the α-quantile of the loss (inverse empirical distribution for a sample), ES the average of
the loss quantiles above α (Acerbi and Tasche, 2002).

| Function | Check | Reference | Result | Status |
| :--- | :--- | :--- | :--- | :--- |
| `historical_var_es` | VaR on six samples (n from 7 to 1,000; α 0.90 to 0.99; ties) | NumPy `quantile(..., method="inverted_cdf")` | equal | pass |
| | ES on the same samples | the definition integrated in exact rational arithmetic, in the test | worst relative difference 2.4e-16 | pass |
| | a whole tail (losses 1..100 at 95%) | hand calculation (VaR 95, ES the mean of 96..100 = 98) | equal | pass |
| `normal_var_es` | three (mean, s.d., α) cases | SciPy's normal quantile; ES as `quad` of the quantile over (α, 1] | 1e-14 (VaR), 1e-9 (ES) relative | pass |
| `lognormal_var_es` | three (μ, σ, horizon, α) cases | SciPy's lognormal quantile; ES by `quad` | 1e-12 (VaR), 1e-8 (ES) relative | pass |
| `monte_carlo_lognormal_var_es` | 5 seeds, 200,000 paths, 10-day 99% | the closed form above | ES within 4 standard errors; VaR within 2% | pass |
| `monte_carlo_european_option` | four options (call ITM, ATM, OTM; a put), three variance-reduction settings | Black-Scholes (`DerivativesEngine`, checked against QuantLib) | within 4 standard errors; |MC − BS| / SE from 0.15 to 0.95 with both reductions | pass |
| | 200 seeds × 10,000 paths, at the money | coverage of the 95% interval | 191 of 200 cover (a binomial(200, 0.95) count lies in 180 to 198 with probability 99.8%) | pass |
| | standard error with antithetic draws and the control variate | plain Monte Carlo, same draws | 5.3 to 11.0 times smaller at 200,000 paths | pass |
| `basel_traffic_light` | 0 to 10 exceptions in 250 days at 99% | Basel Committee (1996), Table 2: zone, plus factor, cumulative probability as printed | all equal (probabilities to the printed two decimals) | pass |
| | type 1 errors, 0 to 10 exceptions | the same paper, Table 1 (accurate model) | equal to the printed one decimal | pass |
| | other sample sizes | the paper's rule (yellow from 95%, red from 99.99%) | zones monotone; no plus factor outside 250 days at 99% | pass |

The binomial probabilities are computed exactly (`fractions.Fraction`), so a count exactly at a zone
boundary is classified by the rule, not by float rounding. The order statistic for VaR is chosen in exact
arithmetic too; for the usual levels (0.90 to 0.995) and samples up to 3,000 days float rounding would not
have changed it, so this is a safeguard, not a fix.

Six deliberate mutations (VaR one order statistic too high, ES without the straddling observation, the red
zone from 99.995%, antithetic draws not negated, the control variate's mean discounted twice, normal ES
divided by α) each make a test fail.

Not covered: multi-asset VaR from a covariance matrix, filtered or weighted historical simulation, VaR
for option books by full revaluation, the Kupiec and Christoffersen tests, and the later Basel standards.

References: Acerbi, C. and Tasche, D. (2002), *Journal of Banking & Finance* 26(7), 1487–1503,
doi:10.1016/S0378-4266(02)00283-2; Glasserman, P. (2003), *Monte Carlo Methods in Financial Engineering*,
Springer, doi:10.1007/978-0-387-21617-1 (chapter 4, variance reduction); Basel Committee on Banking
Supervision (1996), *Supervisory framework for the use of "backtesting" in conjunction with the internal
models approach to market risk capital requirements*, January 1996, Tables 1 and 2.
