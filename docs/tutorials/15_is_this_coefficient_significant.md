# Tutorial 15: Is This Coefficient Significant? Robust Standard Errors

**Who this is for:** economists, quantitative and equity researchers who run or review regressions on time
series (their own, a colleague's or a model's), and students in a first econometrics course; a session in a
course on AI in finance.
**Time:** about 30 minutes. **Cost:** free (no API calls, no network).

## Learning objectives

1. Check a claimed t statistic by recomputing it with standard errors that fit the data.
2. Read the diagnostics that say when ordinary standard errors fail (Breusch-Godfrey, Durbin-Watson,
   Breusch-Pagan).
3. Compute Newey-West (HAC) standard errors, choose the lags from the design, and know which convention a
   package uses.
4. Say what robust standard errors do not fix.

## Where this fits

[Tutorial 09](09_is_this_backtest_real.md) asks whether a trading rule's Sharpe ratio is real. This one asks the
same of a regression coefficient, the usual evidence in a research note. The engine is
`lilavati.core.regression` ([validation](../validation/regression.md)); the market-timing regressions of
Tutorial 09, Step 8 take the same `cov_type="HAC"` option.

## 1. The workflow

An agent is asked: "Does the dividend yield predict next year's stock return?" A model proposes the regression
and the inputs; the tool estimates; the diagnostics decide which standard errors the answer may quote. The
default standard errors of most packages (statsmodels, Stata, R's `lm`) assume errors that are independent of
each other, and code that does not say otherwise gets them.

The data are synthetic, so we know the answer: returns are independent from month to month and nothing predicts
them. Each row pairs the yield today with the return over the next 12 months, so neighbouring rows share 11
months of returns.

```python title="predict_lab.py"
"""Synthetic monthly data in which the dividend yield does NOT predict returns."""

import numpy as np

MONTHS, HORIZON = 360, 12


def world(seed: int) -> tuple[np.ndarray, np.ndarray]:
    """The return over the next 12 months and the dividend yield at the start, one row a month (decimals)."""
    rng = np.random.default_rng(seed)
    returns = rng.normal(0.006, 0.045, MONTHS)  # independent every month: nothing predicts them
    yields = np.empty(MONTHS)
    yields[0] = 0.03
    for t in range(1, MONTHS):  # a slow-moving yield around 3%
        yields[t] = 0.03 + 0.98 * (yields[t - 1] - 0.03) + rng.normal(0, 0.001)
    starts = range(MONTHS - HORIZON)
    forward = np.array([returns[t + 1 : t + 1 + HORIZON].sum() for t in starts])
    return forward, yields[: MONTHS - HORIZON]
```

## 2. The model's answer

```python
from lilavati.core.regression import ols_regression
from predict_lab import world

forward, dividend_yield = world(2)
r = ols_regression(forward, {"yield": dividend_yield}, cov_type="nonrobust")
print(f"slope {r.coefficients['yield']:.2f}, t {r.t_statistics['yield']:.2f}, p {r.p_values['yield']:.4f}, "
      f"n {r.n_obs}")
for line in r.assumptions:
    print("-", line)
```

```text
slope 7.02, t 3.14, p 0.0019, n 348
- The regressors are uncorrelated with the error (no omitted variable or reverse causality).
- The errors have constant variance and are not autocorrelated.
```

"A one-point higher yield goes with a 7-point higher return over the next year, significant at 1%." The
arithmetic is right and the conclusion is wrong. (We picked sample 2 because the ordinary test rejects in it;
Step 5 shows how often that happens.) The result lists the assumptions behind its standard errors, and the second
one can be checked.

## 3. The diagnostics

```python
from lilavati.core.regression import regression_diagnostics
from predict_lab import world

forward, dividend_yield = world(2)
d = regression_diagnostics(forward, {"yield": dividend_yield}, serial_lags=11)
print(f"Durbin-Watson               {d.durbin_watson:.2f}  (about 2 without autocorrelation)")
print(f"Breusch-Godfrey, 11 lags    {d.breusch_godfrey:.1f}, p {d.breusch_godfrey_p_value:.1e}")
print(f"Breusch-Pagan (Koenker)     {d.breusch_pagan:.1f}, p {d.breusch_pagan_p_value:.1e}")
```

```text
Durbin-Watson               0.27  (about 2 without autocorrelation)
Breusch-Godfrey, 11 lags    262.5, p 6.7e-50
Breusch-Pagan (Koenker)     0.3, p 5.9e-01
```

The errors are strongly autocorrelated, as overlapping returns must be, so the ordinary standard errors do not
hold and neither do the heteroskedasticity-robust ones (HC0 to HC3), which also assume no autocorrelation.
Breusch-Pagan finds no sign of changing variance: the problem is dependence, not spread, and switching to HC
standard errors would not have shown it.

## 4. Newey-West standard errors

Newey and West's estimator allows errors that are correlated up to a chosen number of lags. The design gives the
number: 12-month returns sampled monthly overlap for 11 months. The tool refuses to guess it.

```python
import pandas as pd

from lilavati.core.regression import ols_regression
from predict_lab import world

forward, dividend_yield = world(2)
rows = []
for label, options in {
    "ordinary": {"cov_type": "nonrobust"},
    "robust to changing variance (HC1)": {"cov_type": "HC1"},
    "Newey-West, 11 lags": {"cov_type": "HAC", "hac_lags": 11},
}.items():
    r = ols_regression(forward, {"yield": dividend_yield}, **options)
    low, high = r.confidence_intervals["yield"]
    rows.append({"standard errors": label, "slope": r.coefficients["yield"], "se": r.standard_errors["yield"],
                 "t": r.t_statistics["yield"], "p": r.p_values["yield"], "95% low": low, "95% high": high})
print(pd.DataFrame(rows).round(3).to_string(index=False))

try:
    ols_regression(forward, {"yield": dividend_yield}, cov_type="HAC")
except ValueError as err:
    print("without lags:", err)
```

```text
                  standard errors  slope    se     t     p  95% low  95% high
                         ordinary  7.022 2.239 3.136 0.002    2.618    11.426
robust to changing variance (HC1)  7.022 2.462 2.853 0.005    2.181    11.864
              Newey-West, 11 lags  7.022 6.093 1.152 0.250   -4.962    19.007
without lags: cov_type 'HAC' needs hac_lags, the number of lags at which errors may be correlated (for example h - 1 for h-period overlapping returns).
```

The slope is the same in every row; only its uncertainty changes. With Newey-West standard errors the interval
includes zero, and the evidence for predictability is gone.

**Which convention?** Packages differ. This engine multiplies the variance by n / (n − k), as Stata's `newey`
does, and reproduces Stata's printed results. statsmodels leaves the factor out unless you pass
`use_correction=True`. On the 30 observations of Stata's own manual example the standard error is 0.0691 with
the factor and 0.0667 without ([validation](../validation/regression.md)). Ask a model which package and options
produced its number before calling a small difference an error.

## 5. How far to trust the correction

The answer is known here, so count how often each test finds an effect that does not exist. The third row keeps one
observation a year, so that no two returns overlap.

```python
import pandas as pd

from lilavati.core.regression import ols_regression
from predict_lab import world

SAMPLES = 500
found = {"ordinary": 0, "Newey-West, 11 lags": 0, "one row a year, ordinary": 0}
for seed in range(SAMPLES):
    y, x = world(seed)
    tests = {
        "ordinary": ols_regression(y, {"yield": x}, cov_type="nonrobust"),
        "Newey-West, 11 lags": ols_regression(y, {"yield": x}, cov_type="HAC", hac_lags=11),
        "one row a year, ordinary": ols_regression(y[::12], {"yield": x[::12]}, cov_type="nonrobust"),
    }
    for name, r in tests.items():
        found[name] += r.p_values["yield"] <= 0.05
print(pd.Series(found).div(SAMPLES).rename("false discoveries at 5%").map("{:.1%}".format).to_string())
```

```text
ordinary                    53.0%
Newey-West, 11 lags         15.6%
one row a year, ordinary     5.4%
```

The ordinary test "discovers" predictability in about half of the samples. Newey-West cuts that to about one in
six, which is still three times the 5% it promises: it is a large-sample result, and a yield this persistent
leaves little independent information in 30 years. One row a year is close to 5%. A careful note reports the
Newey-West interval, says that it is probably too narrow, and shows the non-overlapping regression beside it.

## What can go wrong

- **Too few lags.** Autocorrelation beyond `hac_lags` is taken as zero. Start from the design (h − 1 for
  h-period overlapping returns) and check that a few more lags do not change the conclusion.
- **Rows out of order.** HAC, Durbin-Watson and Breusch-Godfrey need time order and equal spacing. Sort first;
  the tool cannot tell.
- **A dummy for one date.** Its observation is fitted exactly and its residual is zero, so robust standard errors
  are undefined or far too small. The tool refuses this. The first draft of this engine returned a number for
  HC3 made of rounding error, because a leverage of 1 is computed as 0.9999999999999999.
- **Treating "robust" as "right".** Robust standard errors leave the coefficient as it was. An omitted variable, a
  lagged dependent variable with autocorrelated errors, or two unrelated trending series give a wrong
  coefficient with any standard error. For trending series, test for a unit root first
  ([Tutorial 02](02_statistical_arbitrage_and_execution_agent.md)).
- **Reading a large p-value as proof.** A Breusch-Godfrey p-value of 0.4 does not show that the errors are
  independent.

## Using this with Claude Code

The `lilavati-dev` skill loads when you work in this repository. Try:

> "Here is a regression table from a research note, with the data in `returns.csv`. Recompute it with
> `lilavati.core.regression`, run the diagnostics, and tell me which standard errors the note should have used."

There is no MCP tool for regressions yet; an agent calls the Python functions.

## Exercises

1. Rerun Step 4 with 5, 11, 17 and 24 lags. Which conclusions change?
2. In `predict_lab.py`, lower the yield's persistence from 0.98 to 0.5 and rerun Step 5. Why does the ordinary
   test improve so much?
3. Make the yield matter: add `0.02 * (yields[t] - 0.03) / 0.005` to the 12-month return. How often does each test
   find it, and what does the one-row-a-year test lose?
4. Take the two funds of Tutorial 09, Step 8 and rerun the timing regressions with `cov_type="HAC", hac_lags=3`.
   Do the conclusions hold?
5. Write a test that pins the Newey-West standard error of a five-row regression to a hand calculation.

## For instructors

- **Discussion:** the model's arithmetic in Step 2 has no error. Who is responsible for the wrong conclusion, and
  what should a reviewer ask for by default?
- **Assessment idea:** give students a published predictive regression with overlapping returns; ask for the
  horizon, the sampling frequency, the implied number of lags and what the paper used.
- **Common misconception:** more rows mean more information. Monthly sampling of 12-month returns gives 12 times
  the rows and far less than 12 times the information.
