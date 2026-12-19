# Tutorial 13: Checking a Model's Value at Risk

**Who this is for:** risk analysts and quants who check VaR and expected shortfall figures (their own, a
colleague's or a model's), and students meeting market risk for the first time; a session in a course on
AI in finance.
**Time:** about 35 minutes. **Cost:** free (no API calls, no network).

## Learning objectives

1. Compute historical and normal value at risk (VaR) and expected shortfall (ES), and state the
   convention behind each number.
2. Catch a scaling error in a model's VaR before it reaches a report.
3. Backtest a VaR model and read the Basel traffic-light zone it lands in.
4. Price an option by Monte Carlo with a standard error, and check it against the closed form.

## Where this fits

[Tutorial 12](12_reviewing_model_answers.md) reviews a model's answer by recomputing it with tools. This
tutorial does the same for the quantitative analyst's daily numbers: VaR, ES, a backtest and a Monte
Carlo price ([Tutorial 14](14_returns_on_dated_cash_flows.md) does the same for a deal's IRR). The engine is `lilavati.core.risk` ([validation](../validation/risk.md)); its conventions are
in its docstring, and every number below comes from it.

## 1. The workflow

An agent is asked: "What is the 10-day 99% VaR of this book, and does the VaR model pass its backtest?"
The model proposes a method and the inputs; the tools compute; the backtest and its zone are the check.
The data is an illustrative book (synthetic, seeded): 500 days of fat-tailed daily P&L in USD.

```python title="book.py"
"""Two years of daily P&L for an illustrative trading book (synthetic, seeded; not a real desk)."""

import numpy as np


def daily_pnl(seed: int = 7, days: int = 500) -> np.ndarray:
    """Fat-tailed daily P&L in USD: Student t with 3 degrees of freedom, scaled to a 1m daily s.d."""
    rng = np.random.default_rng(seed)
    t = rng.standard_t(3, size=days)
    return 1_000_000 * t / np.sqrt(3.0)  # a t(3) variable has variance 3
```

## 2. A model's 10-day VaR

A model answered with 2.33 × the daily standard deviation × 10. Recompute it:

```python
import math

from book import daily_pnl
from lilavati.core.risk import normal_var_es

pnl = daily_pnl()[:250]
mean, sd = float(pnl.mean()), float(pnl.std(ddof=1))
model_answer = 2.33 * sd * 10  # what a model proposed for the 10-day 99% VaR
one_day = normal_var_es(mean=mean, std=sd, alpha=0.99)
ten_day = normal_var_es(mean=10 * mean, std=sd * math.sqrt(10), alpha=0.99)
print(f"model's 10-day VaR:   {model_answer:>12,.0f}")
print(f"normal 1-day VaR:     {one_day.var:>12,.0f}")
print(f"normal 10-day VaR:    {ten_day.var:>12,.0f}  (i.i.d. normal days: mean x 10, s.d. x sqrt(10))")
print(f"model / tool:         {model_answer / ten_day.var:>12.2f}")
```

```text
model's 10-day VaR:     18,145,927
normal 1-day VaR:        1,962,553
normal 10-day VaR:       7,237,299  (i.i.d. normal days: mean x 10, s.d. x sqrt(10))
model / tool:                 2.51
```

The model multiplied the standard deviation by 10 instead of √10. Under independent, identically
distributed normal days the standard deviation grows with the square root of time and the mean with
time. Whether daily P&L is close to that is an assumption to state, not a fact; the tool does not scale
for you.

## 3. Historical against normal

```python
import pandas as pd

from book import daily_pnl
from lilavati.core.risk import historical_var_es, normal_var_es

pnl = daily_pnl()[:250]
rows = []
for alpha in (0.95, 0.99):
    h = historical_var_es(pnl, alpha)
    n = normal_var_es(mean=float(pnl.mean()), std=float(pnl.std(ddof=1)), alpha=alpha)
    rows += [{"alpha": alpha, "method": "historical", "VaR": h.var, "ES": h.es},
             {"alpha": alpha, "method": "normal", "VaR": n.var, "ES": n.es}]
print(pd.DataFrame(rows).to_string(index=False, float_format=lambda v: f"{v:,.0f}" if v > 1 else f"{v:.2f}"))
```

```text
 alpha     method       VaR        ES
  0.95 historical 1,544,997 2,317,664
  0.95     normal 1,431,809 1,757,235
  0.99 historical 2,664,444 2,995,530
  0.99     normal 1,962,553 2,226,461
```

The book's P&L has fat tails, so at 99% the normal model understates both VaR and ES by about a
quarter (26%). Historical VaR is the k-th smallest loss with k = ⌈n·α⌉ (at 99% and 250 days, the 248th);
historical ES averages the loss quantiles above α, splitting the observation that straddles it.

## 4. Backtest and the traffic light

Estimate each VaR on the first year and count the days in the second year whose loss exceeded it:

```python
from book import daily_pnl
from lilavati.core.risk import basel_traffic_light, count_exceptions, historical_var_es, normal_var_es

pnl = daily_pnl()
fit, test = pnl[:250], pnl[250:]  # estimate on year 1, backtest on year 2
for name, var in [("normal", normal_var_es(float(fit.mean()), float(fit.std(ddof=1)), 0.99).var),
                  ("historical", historical_var_es(fit, 0.99).var)]:
    x = count_exceptions(test, var)
    light = basel_traffic_light(x)
    print(f"{name:<10} VaR {var:>10,.0f}: {x} exceptions in 250 days -> {light.zone} zone "
          f"(P(X <= {x}) = {light.cumulative_probability:.2%}, plus factor {light.plus_factor})")
```

```text
normal     VaR  1,962,553: 5 exceptions in 250 days -> yellow zone (P(X <= 5) = 95.88%, plus factor 0.4)
historical VaR  2,664,444: 2 exceptions in 250 days -> green zone (P(X <= 2) = 54.32%, plus factor 0.0)
```

The zones are the Basel Committee's (1996): with 250 days at 99% coverage, a count whose cumulative
binomial probability reaches 95% is yellow and 99.99% red, which puts yellow at 5 to 9 exceptions and
red at 10 or more. The probabilities match the Committee's Table 2 to the printed two decimals
(`tests/reference/test_risk_reference.py`). The plus factor is the table's increase in the capital
multiplier.

## 5. A Monte Carlo price with error bars

```python
import pandas as pd

from lilavati.core.risk import black_scholes_reference, monte_carlo_european_option

args = dict(spot=100.0, strike=100.0, time_to_maturity=1.0, risk_free_rate=0.05, volatility=0.2)
bs = black_scholes_reference(**args)
rows = []
for anti, cv in [(False, False), (True, False), (True, True)]:
    mc = monte_carlo_european_option(**args, n_paths=100_000, seed=11, antithetic=anti, control_variate=cv)
    rows.append({"antithetic": anti, "control variate": cv, "price": mc.price, "std error": mc.standard_error,
                 "covers BS": mc.ci_low <= bs <= mc.ci_high})
print(f"Black-Scholes: {bs:.4f}")
print(pd.DataFrame(rows).round(4).to_string(index=False))
```

```text
Black-Scholes: 10.4506
 antithetic  control variate   price  std error  covers BS
      False            False 10.4534     0.0465       True
       True            False 10.4503     0.0328       True
       True             True 10.4521     0.0087       True
```

A Monte Carlo price is an estimate: report it with its standard error. Antithetic draws and the
discounted terminal price as a control variate cut the standard error by about five times here at the
same number of draws. Over 200 seeds the 95% intervals covered the Black-Scholes price 191 times
([validation](../validation/risk.md)).

## What can go wrong

- **Square-root-of-time scaling** (Step 2) assumes independent, identically distributed returns. With
  autocorrelation or volatility clustering it understates or overstates; the tool leaves the choice to
  you and the docstring says so.
- **Sign conventions.** The engine takes P&L with gains positive and reports VaR and ES as losses. Passing
  losses as P&L flips the tail you measure; the cash-flow sign loop in Tutorial 12 is the same mistake in
  another place.
- **Quantile conventions differ.** Spreadsheet functions and libraries interpolate between observations
  in different ways; at 250 days the 99% VaR can move from the 248th to between the 247th and 248th
  loss. State the definition (inverse empirical distribution here).
- **A normal VaR on fat-tailed P&L** passes in calm years and fails in the backtest (Step 4).
- **A Monte Carlo price without its standard error** cannot be checked. Seed it, and report the error.

## Using this with Claude Code

- Ask an assistant such as Claude Code, in this repository, to compute a VaR with `lilavati.core.risk`
  and to quote the method, alpha, horizon and scaling it used. No MCP tool exposes the risk engine yet
  (it would change the tool count the papers quote; `TODO.md`).
- The `lilavati-dev` skill holds the rules behind these checks (exact boundaries, conventions in the
  docstring, references next to expected values).

## Exercises

1. Recompute Step 3 at 97.5%. Does the gap between the two methods grow or shrink, and why?
2. Replace the t(3) book by a normal one (`rng.standard_normal`) and rerun Step 4. What zone does the
   normal VaR land in now?
3. For 500 backtest days, find the exception counts that start the yellow and red zones with
   `basel_traffic_light(x, n=500)`. Why is there no plus factor?
4. In Step 5, double the number of paths. By how much does each standard error fall?
5. Write a test that pins Step 2's one-day normal VaR to a hand calculation from the mean and standard
   deviation.

## For instructors

- **Lab:** give students a model's VaR memo with a scaling error and a normal assumption; they recompute
  with the tools, backtest it and write the reviewer's note.
- **Discussion:** the normal VaR was in the yellow zone with five exceptions; an accurate 99% model would
  give five or more 10.8% of the time (Table 1 of the Committee's paper). When is a yellow zone bad luck?
- **Assessment idea:** a Monte Carlo price reported without a standard error; students estimate the error
  and decide whether the price disagrees with the closed form.
