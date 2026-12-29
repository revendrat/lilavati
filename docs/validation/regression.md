# Regression and robust standard errors (`core/regression.py`)

Added 2026-12-29. Tests: `tests/reference/test_regression_reference.py` and `tests/test_regression.py` (input
checks); running the reference file as a script prints the figures below. Conventions are in the module docstring:
a constant is always included; HC1 and HAC carry the factor n / (n − k); HAC uses Bartlett weights
1 − l / (L + 1) and needs the number of lags L; p-values use the t distribution on n − k degrees of freedom.

| Check | Reference | Measured | Status |
| :--- | :--- | :--- | :--- |
| Coefficients, standard errors, t, p-values and 95 per cent intervals with HC1 and with Newey-West at 4 lags; US investment growth on GDP growth and the lagged real rate, 202 quarters | Stata's results for `regress ..., vce(robust)` and `newey ..., lag(4)`, stored in statsmodels' test suite; public-domain data | worst relative difference 2.4e-10 | pass |
| `newey usr idle, lag(3)`, 30 observations | Stata manual [TS] newey, example 2 | all printed digits (standard errors 0.0690927 and 6.327031) | pass (local data) |
| `newey price weight displ, lag(0)` equals `vce(robust)` | Stata manual [TS] newey, example 1 | all printed digits (0.7808755, 7.436967, 1129.602), with HAC at 0 lags and with HC1 | pass (local data) |
| Durbin-Watson and Breusch-Godfrey on Klein's consumption data, then with two lags of consumption | Stata manual [R] regress postestimation time series, example 1 | all printed digits (0.3217998; 14.264; 0.107 and 0.358) | pass (local data) |
| 12 seeded samples of 20 to 40 observations, 2 or 3 regressors (one of size 1e10 next to one of size 0.01), 1 to 5 lags | the manuals' formulas in exact rational arithmetic on the binary value of each input; t and chi-squared tails from SciPy | worst relative error: coefficients 2.1e-14; variances 1.0e-14 (nonrobust, HC0-HC3) and 2.5e-13 (HAC); Durbin-Watson, Breusch-Godfrey, Breusch-Pagan and VIF 4.9e-15; p-values 1.1e-12 | pass |
| Market-timing regressions with HAC, 2 lags | the same exact formula | below 1e-9 | pass |
| Breusch-Godfrey and Breusch-Pagan when nothing is wrong, 400 samples of 150 | nominal 5 per cent | rejection rates between 2 and 9 per cent | pass |
| An observation fitted alone by a dummy (leverage 1) | the residual is zero, so HC2 and HC3 are 0/0 and HC0, HC1 and HAC understate the error | `ValueError` for every robust type | **fixed** in development: HC3 returned a number made of rounding error |

"Local data" rows read Stata's example datasets from the git-ignored `data/raw/stata/`
(`idle2.dta`, `auto.dta` and `klein.dta` from stata-press.com/data/r19, found by SHA-256). We do not redistribute
them, so those tests are skipped in CI.

Twelve deliberate mutations (no n / (n − k) factor for HAC; one lag too many; HC0 for HC1; wrong degrees of freedom
in each test; the first lagged residuals not set to zero; an uncentred R²; normal for t p-values; a one-sided
interval; the square root of the VIF; no leverage check; no column scaling) each make a test fail.

## How far to trust HAC standard errors

They are a large-sample result. Below, y and x are independent AR(1) series with coefficient φ, so the true slope
is zero and a 5 per cent test should reject in 5 per cent of samples (1,000 samples per row):

| φ | n | lags | nonrobust | HC1 | HAC |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 0.0 | 200 | 8 | 4.4% | 5.1% | 6.3% |
| 0.7 | 200 | 8 | 25.6% | 27.1% | 11.5% |
| 0.9 | 200 | 8 | 52.2% | 54.4% | 21.9% |
| 0.9 | 200 | 20 | 52.2% | 54.4% | 20.3% |
| 0.9 | 1,000 | 20 | 52.0% | 52.2% | 9.6% |

HAC removes most of the over-rejection and not all of it. HC standard errors do nothing about autocorrelation.

Not covered: automatic lag selection, prewhitening, fixed-b critical values, clustered or panel standard errors,
weighted least squares, Durbin-Watson bounds or p-values. Breusch-Godfrey assumes constant error variance.

References: StataCorp, *Stata Time Series Reference Manual*, "newey" (stata.com/manuals/tsnewey.pdf), and *Stata Base
Reference Manual*, "regress postestimation time series" and "regress postestimation", read 2026-12-29. They cite
Newey, W. K. and West, K. D. (1987), *Econometrica* 55, 703-708, doi:10.2307/1913610, and White, H. (1980),
*Econometrica* 48, 817-838, doi:10.2307/1912934; the originals were not read (NBER refuses automated downloads of
the working-paper version).
