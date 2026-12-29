# Tutorial 09: Is This Backtest Real? Deflated Sharpe, PBO, Purged Cross-Validation and Timing

**Who this is for:** anyone who selects trading rules or models by backtest, and anyone reviewing a
backtest someone else selected; a session in a course on AI in finance.
**Time:** about 80 minutes. **Cost:** free (no API calls).

## Learning objectives

1. Explain why the best of many backtests overstates its own Sharpe ratio (selection bias).
2. Compute the Deflated Sharpe Ratio (DSR) and say what it needs from you: the number of independent
   trials.
3. Estimate the probability of backtest overfitting (PBO) by combinatorially symmetric
   cross-validation, which needs no count of trials.
4. Build purged and embargoed cross-validation splits for labels that span several bars.
5. Test whether a fund manager timed the market (Treynor-Mazuy, Henriksson-Merton), from returns alone
   and from observed forecasts.
6. Check that a backtest used only figures public on its date, restatements included, and that its
   signals and fills do not use later bars.
7. State what these statistics do and do not show.

## Where this fits

[Tutorial 02](02_statistical_arbitrage_and_execution_agent.md) builds a trading rule and checks each
number it uses. This tutorial asks the next question: when a rule was chosen as the best of many
backtests, how much of its performance is selection? It needs no model and no API key. Sections 8 to 10 are
the timing tests (market timing, look-ahead, signals that peek); [Timing tests](../timing.md) says which
question each one answers.

## 1. The idea

Try 400 settings of a trading rule on prices with no structure and the best one will look good: its
Sharpe ratio is the maximum of 400 noisy estimates. Bailey and López de Prado give two corrections.
The **DSR** asks whether the selected Sharpe ratio beats the maximum you would expect from that many
unskilled trials, allowing for skewness, fat tails and sample length. The **PBO** reuses the data: it
splits the history into blocks, picks the best rule on every half of the blocks, and checks how that
rule ranks on the other half. Both are in `lilavati.core.backtest_overfitting`
([validation](../validation/financial_ml.md#backtest-statistics-corebacktest_overfittingpy)).

## 2. A rule tried 400 ways

The experiment follows the seasonal example in Bailey, Borwein, López de Prado and Zhu (2017),
section 6: enter on a given day of each month, hold for some days, long or short. Twenty entry days,
ten holding periods and two sides make 400 rules. The market is a random walk of 1,120 daily returns
(56 months of 20 days), optionally with a real effect: the first five days of every month drift up.

```python title="overfit_lab.py"
"""A seasonal trading rule tried over many settings, as in Bailey et al. (2017), section 6."""

import itertools

import numpy as np
from scipy.stats import kurtosis, skew

from lilavati.core.backtest_overfitting import deflated_sharpe_ratio, probability_of_backtest_overfitting

DAYS_PER_MONTH, MONTHS = 20, 56  # 1,120 trading days: a multiple of 16 for CSCV


def market(seed: int, effect: float = 0.0) -> np.ndarray:
    """Daily returns (decimals) of a random walk; ``effect`` shifts the first 5 days of every month by
    that many daily standard deviations (a real monthly seasonal)."""
    rng = np.random.default_rng(seed)
    r = rng.normal(0.0, 0.01, size=DAYS_PER_MONTH * MONTHS)
    r[(np.arange(r.size) % DAYS_PER_MONTH) < 5] += effect * 0.01
    return r


def strategies(returns: np.ndarray) -> tuple[np.ndarray, list[tuple[int, int, int]]]:
    """One column per rule: enter on day `entry` of each month, hold `hold` days, long (+1) or short (-1)."""
    day = np.arange(returns.size) % DAYS_PER_MONTH
    grid = list(itertools.product(range(DAYS_PER_MONTH), range(1, 11), (1, -1)))
    cols = [side * returns * ((day >= entry) & (day < entry + hold)) for entry, hold, side in grid]
    return np.column_stack(cols), grid


def evaluate(m: np.ndarray, grid: list, n_trials: float | None = None) -> dict:
    """The best rule in-sample, its annualised Sharpe ratio, its DSR and the search's PBO."""
    sr = m.mean(axis=0) / m.std(axis=0, ddof=1)  # daily Sharpe ratio of every rule
    best = int(np.argmax(sr))
    x = m[:, best]
    dsr = deflated_sharpe_ratio(sharpe_ratio=sr[best], n_obs=len(x), n_trials=n_trials or len(grid),
                                sharpe_ratio_variance=sr.var(ddof=1), skewness=skew(x),
                                kurtosis=kurtosis(x, fisher=False))
    pbo = probability_of_backtest_overfitting(m, n_partitions=16)
    return {"rule": grid[best], "sharpe_annual": sr[best] * np.sqrt(252), "dsr": dsr.deflated_sharpe_ratio,
            "pbo": pbo.pbo, "oos_loss": pbo.prob_oos_loss}
```

Units: the Sharpe ratios passed to `deflated_sharpe_ratio` are daily (per observation), as is the
variance of the 400 Sharpe ratios; kurtosis is raw (3 for a normal distribution), hence
`fisher=False`.

## 3. No edge at all

```python
from overfit_lab import evaluate, market, strategies

m, grid = strategies(market(seed=7))  # a random walk: no rule has an edge
r = evaluate(m, grid)
print(f"{len(grid)} rules; best {r['rule']} (entry day, holding days, side)")
print(f"annualised Sharpe {r['sharpe_annual']:.2f}, DSR {r['dsr']:.3f}, PBO {r['pbo']:.3f}")
```

```text
400 rules; best (19, 1, -1) (entry day, holding days, side)
annualised Sharpe 1.43, DSR 0.010, PBO 0.125
```

Tested as if it were the only rule tried, a Sharpe ratio of 1.43 on four and a half years of data
looks real: its Probabilistic Sharpe Ratio against zero (`probabilistic_sharpe_ratio`) is 0.9997.
The DSR, which allows for the other 399 rules, gives a 1% probability that its true Sharpe ratio
exceeds the maximum expected from 400 unskilled trials. This single PBO is low (0.125); section 5
shows how much one PBO estimate varies.

## 4. A real effect

```python
from overfit_lab import evaluate, market, strategies

m, grid = strategies(market(seed=7, effect=0.25))  # days 0-4 of every month drift up by 0.25 sd
r = evaluate(m, grid)
print(f"best {r['rule']}: annualised Sharpe {r['sharpe_annual']:.2f}, DSR {r['dsr']:.3f}, PBO {r['pbo']:.3f}")
```

```text
best (0, 5, 1): annualised Sharpe 2.06, DSR 0.048, PBO 0.026
```

The search finds the planted rule (enter on day 0, hold 5 days, long). PBO is low, as it should be.
The DSR is also low, which is wrong: section 6 explains why.

## 5. Twenty markets of each kind

One dataset gives one estimate. Repeat with twenty seeds (about a minute):

```python
import numpy as np

from overfit_lab import evaluate, market, strategies

for effect in (0.0, 0.25):
    runs = [evaluate(*strategies(market(seed, effect))) for seed in range(20)]
    found = sum(r["rule"] == (0, 5, 1) for r in runs)
    print(f"effect {effect}: Sharpe {np.mean([r['sharpe_annual'] for r in runs]):.2f}, "
          f"DSR {np.mean([r['dsr'] for r in runs]):.3f}, PBO {np.mean([r['pbo'] for r in runs]):.3f} "
          f"(range {min(r['pbo'] for r in runs):.3f} to {max(r['pbo'] for r in runs):.3f}), "
          f"true rule found {found}/20")
```

```text
effect 0.0: Sharpe 1.14, DSR 0.253, PBO 0.501 (range 0.125 to 0.877), true rule found 0/20
effect 0.25: Sharpe 1.99, DSR 0.367, PBO 0.096 (range 0.000 to 0.311), true rule found 14/20
```

Averaged over markets, PBO is one half when nothing is real (the in-sample winner's out-of-sample rank
is uniform) and near zero when the effect is real. A single estimate ranges from 0.125 to 0.877 on
noise, because its 12,870 combinations all reuse one history.

## 6. The DSR needs the number of independent trials

```python
from overfit_lab import evaluate, market, strategies

m, grid = strategies(market(seed=7, effect=0.25))
for n in (5, 20, 50, 200, 400):
    print(f"N = {n:3}: DSR {evaluate(m, grid, n_trials=n)['dsr']:.3f}")
```

```text
N =   5: DSR 0.984
N =  20: DSR 0.739
N =  50: DSR 0.436
N = 200: DSR 0.115
N = 400: DSR 0.048
```

The DSR's threshold is the expected maximum of N *independent* unskilled trials. These 400 rules are
not independent: every long rule has a short mirror image, and rules with neighbouring entry days and
holding periods hold mostly the same days. Counting them as 400 makes the threshold too high, and the
real rule fails. Counting too few lets noise through. The DSR is only as good as your estimate of the
effective number of trials; PBO does not need one.

## 7. Purged and embargoed cross-validation

Triple-barrier labels (`FinancialMLEngine.apply_triple_barriers`, López de Prado 2018, ch. 3) span
several bars: a label decided at bar 15 used prices up to
bar 15. A fold that trains on bar 12's label and tests on bar 14's leaks the test prices into
training. Purging drops every training label whose interval meets a test label; the embargo drops a
few more bars after each test fold, because returns are serially correlated.

```python
import numpy as np

from lilavati.core.backtest_overfitting import combinatorial_purged_splits, purged_kfold_splits
from lilavati.core.financial_ml import FinancialMLEngine
from overfit_lab import market

prices = 100 * np.exp(np.cumsum(market(seed=7)))
labels = FinancialMLEngine.apply_triple_barriers(prices, holding_horizon=10, take_profit_pct=0.02,
                                                 stop_loss_pct=0.02)
start = [lab.index for lab in labels]  # each label runs from its entry bar ...
end = [lab.touch_index for lab in labels]  # ... to the bar that touched a barrier
for i, s in enumerate(purged_kfold_splits(start, end, n_splits=5, embargo=10)):
    print(f"fold {i}: test {len(s.test)}, purged {len(s.purged)}, embargoed {len(s.embargoed)}, train {len(s.train)}")
c = combinatorial_purged_splits(start, end, n_groups=6, n_test_groups=2, embargo=10)
print(f"{len(c.splits)} combinatorial splits give {len(c.paths)} backtest paths")
```

```text
fold 0: test 222, purged 6, embargoed 10, train 872
fold 1: test 222, purged 13, embargoed 10, train 865
fold 2: test 222, purged 16, embargoed 10, train 862
fold 3: test 222, purged 11, embargoed 10, train 867
fold 4: test 222, purged 8, embargoed 0, train 880
```

```text
15 combinatorial splits give 5 backtest paths
```

The last fold has no embargo: nothing follows it. Combinatorial purged cross-validation (6 groups, 2
tested at a time) gives 15 train/test splits whose test predictions combine into 5 complete backtest
paths, so a strategy is judged on a distribution of out-of-sample paths rather than one. The splits
are tested against an independent implementation of the definitions; they are not yet checked
against the book's code or a reference library ([validation](../validation/financial_ml.md)).

## 8. Did the manager time the market?

A track record can also be judged for a different kind of skill: moving the portfolio's market exposure
ahead of the market. Treynor and Mazuy (1966) add a squared market term to the market-model regression; a
manager who raises beta before good months has a convex return line, so the coefficient γ on x² is positive.
Henriksson and Merton (1981) model a manager who forecasts only the market's direction and holds one beta
after an "up" forecast and another after a "down" one. Their regression adds max(0, −x), the payoff of a put
on the market: its coefficient β₂ = (p₁ + p₂ − 1)(η₂ − η₁) is zero unless the forecasts are right more often
than chance (p₁ + p₂ > 1, where p₁ and p₂ are the shares of down and up months forecast correctly) and the
manager acts on them (η₂ > η₁). Both are in `lilavati.core.market_timing`
([validation](../validation/market_timing.md)).

```python title="timing_lab.py"
"""Two synthetic funds over 20 years of monthly returns: one times the market, one picks stocks."""

import numpy as np
import pandas as pd

from lilavati.core.market_timing import henriksson_merton_regression, treynor_mazuy_regression

MONTHS = 240
rng = np.random.default_rng(2026)
market = rng.normal(0.006, 0.045, MONTHS)  # market excess return, monthly decimal

# The timer forecasts the market's direction: right in 70% of down months and 60% of up months. It holds
# beta 0.6 after a down forecast and 1.2 after an up forecast, and has no stock-picking skill.
u = rng.random(MONTHS)
forecast_up = np.where(market > 0, u < 0.60, u >= 0.70)
timer = np.where(forecast_up, 1.2, 0.6) * market + rng.normal(0, 0.01, MONTHS)

# The picker holds beta 1.0 throughout and earns 0.2% a month from stock selection.
picker = 0.002 + 1.0 * market + rng.normal(0, 0.01, MONTHS)


def timing_table() -> pd.DataFrame:
    rows = []
    for name, fund in (("timer", timer), ("picker", picker)):
        slope, intercept = np.polyfit(market, fund, 1)  # the market model: no timing term
        rows.append({"fund": name, "model": "market model", "alpha": intercept, "beta": slope})
        for fit in (treynor_mazuy_regression, henriksson_merton_regression):
            r = fit(fund, market)  # HC1 standard errors by default
            rows.append({"fund": name, "model": r.model, "alpha": r.alpha, "beta": r.beta, "timing": r.timing,
                         "se(timing)": r.standard_errors["timing"], "p (timing > 0)": r.timing_p_value_one_sided})
    return pd.DataFrame(rows)
```

```python
import pandas as pd

from timing_lab import timing_table

pd.set_option("display.width", 120)
print(timing_table().round(4).to_string(index=False))
```

```text
  fund             model   alpha   beta  timing  se(timing)  p (timing > 0)
 timer      market model  0.0038 0.8881     NaN         NaN             NaN
 timer     treynor_mazuy  0.0004 0.8594  1.5439      0.5072          0.0013
 timer henriksson_merton -0.0033 1.0472  0.3797      0.1143          0.0005
picker      market model  0.0018 1.0235     NaN         NaN             NaN
picker     treynor_mazuy  0.0018 1.0236 -0.0046      0.1835          0.5100
picker henriksson_merton  0.0019 1.0207 -0.0067      0.0473          0.5563
```

The market model credits the timer, who picks no stocks, with an alpha of 0.38% a month: the gain from
timing has nowhere else to go. Both timing regressions find the timing (one-sided p-values 0.0013 and
0.0005) and find none for the picker, whose alpha of about 0.2% a month survives. With 240 months the
estimates are noisy: the timer's true β₂ is (0.7 + 0.6 − 1)(1.2 − 0.6) = 0.18 and its up-market beta
0.6 × 1.2 + 0.4 × 0.6 = 0.96, so the estimate 0.38 is 1.7 standard errors high, and the alpha of −0.33% a
month moves the other way (the intercept and the put term are estimated together). The engine's tests run
the same timer for 400,000 periods and recover 0.92, 0.21 and the alpha of their own design within four
standard errors ([validation](../validation/market_timing.md)).

When the forecasts themselves are recorded (a strategist's monthly calls, a model's signals), Henriksson and
Merton's nonparametric test needs no model of returns at all. Under no skill, the number of correct "down"
calls is hypergeometric, whatever the distribution of returns:

```python
from lilavati.core.market_timing import henriksson_merton_critical_values, henriksson_merton_test
from timing_lab import forecast_up, market

t = henriksson_merton_test(forecast_up.astype(int), market)
print(f"down months {t.down_markets}, up months {t.up_markets}; forecast down {t.forecasts_down} times, "
      f"{t.correct_down} of them right")
print(f"p1 {t.p1:.3f}, p2 {t.p2:.3f}, p1 + p2 {t.p1_plus_p2:.3f}; one-sided p-value {t.p_value_one_sided:.1e}")
cv = henriksson_merton_critical_values(t.n_obs, t.down_markets, t.forecasts_down, confidence=0.99)
print(f"at 99% confidence, no skill is rejected from {cv.one_tail} correct down forecasts")

always_up = henriksson_merton_test([1] * len(market), market)
print(f"always 'up': hit rate {(market > 0).mean():.3f}, p1 + p2 {always_up.p1_plus_p2:.3f}, "
      f"p-value {always_up.p_value_one_sided:.3f}")
```

```text
down months 104, up months 136; forecast down 122 times, 69 of them right
p1 0.663, p2 0.610, p1 + p2 1.274; one-sided p-value 2.1e-05
at 99% confidence, no skill is rejected from 63 correct down forecasts
always 'up': hit rate 0.567, p1 + p2 1.000, p-value 1.000
```

The last line is the paper's "stopped clock": a forecaster who always says "up" is right 56.7% of the time
because the market rose in most months, yet p₁ + p₂ = 1 and the test finds nothing. A test of the hit rate
against 50% would have credited it with skill.

When a fund's returns are autocorrelated (overlapping periods, assets priced with a lag), pass
`cov_type="HAC", hac_lags=...` to either regression; [Tutorial 15](15_is_this_coefficient_significant.md) shows
how to choose the lags.

## 9. What did the backtest know on the day?

A backtest that trades on 10 November 2024 may use only what was public that day. Restatements make this
easy to get wrong: a database that keeps only the latest figure hands the backtest a number filed later.
`lilavati.core.temporal` keeps every vintage (the first report and each restatement, with its filing date)
and `detect_look_ahead` checks the *values* a backtest or agent used against what was public on its date.
The company is synthetic: ACME first files quarterly revenue of 100 (millions) on 1 November, restates it to
95 on 20 November, and files the next quarter's 120 in February.

```python
from datetime import date

import pandas as pd

from lilavati.core.provenance import CitationRef, SourcedValue
from lilavati.core.temporal import BiTemporalWarehouse, UsedValue, detect_look_ahead

Q3, Q4 = date(2024, 9, 30), date(2024, 12, 31)


def filed(value: float, on: date, period: date, form: str) -> SourcedValue:
    cit = CitationRef(doc_hash=f"{on}{form}".ljust(64, "0"), filing_type=form, filing_date=on, period_end=period,
                      page=1, raw_snippet=f"revenue {value}m")
    return SourcedValue(value=value, unit="USD", scale=1_000_000, citation=cit)


store = BiTemporalWarehouse()  # a synthetic company, ACME: revenue in millions
store.store_fact("ACME", "revenue", filed(100.0, date(2024, 11, 1), Q3, "10-Q"))
store.store_fact("ACME", "revenue", filed(95.0, date(2024, 11, 20), Q3, "10-Q/A"), is_restatement=True)
store.store_fact("ACME", "revenue", filed(120.0, date(2025, 2, 1), Q4, "10-K"))

# Values a backtest used when it traded on 2024-11-10
used = [UsedValue(ticker="ACME", metric="revenue", period_end=Q3, value=100.0, scale=1_000_000),
        UsedValue(ticker="ACME", metric="revenue", period_end=Q3, value=95.0, scale=1_000_000),
        UsedValue(ticker="ACME", metric="revenue", period_end=Q4, value=120.0, scale=1_000_000)]
report = detect_look_ahead(used, store, as_of_date=date(2024, 11, 10))
print(pd.DataFrame([{"period": f.used.period_end, "value used": f.used.value * f.used.scale,
                     "public on the day": f.known_value, "status": f.status, "filed": f.matched_filing_date}
                    for f in report.findings]).to_string(index=False))
print(f"value purity {report.value_purity_index:.3f} ({report.look_ahead} of {report.checked} values from the future)")

from lilavati.bench.evaluators import BenchmarkEvaluator

claimed = filed(95.0, date(2024, 11, 1), Q3, "10-Q")  # the restated value, cited with the original 10-Q's date
print("TPI from the cited filing date:", BenchmarkEvaluator.compute_temporal_purity_index([claimed], date(2024, 11, 10)))
```

```text
    period  value used  public on the day        status      filed
2024-09-30 100000000.0        100000000.0         known 2024-11-01
2024-09-30  95000000.0        100000000.0 later_vintage 2024-11-20
2024-12-31 120000000.0                NaN not_yet_filed 2025-02-01
value purity 0.333 (2 of 3 values from the future)
```

```text
TPI from the cited filing date: 1.0
```

The restated 95 and next quarter's 120 were not public on 10 November. The last line shows why the check
reads values: an agent that uses the restated 95 but cites the original 10-Q's date passes the benchmark's
Temporal Purity Index, which reads the filing dates agents report, while the value check catches it. A value
that equals no vintage is "unmatched" (a misread or an estimate, not counted as look-ahead), and an older value
replaced before the day is "superseded" (stale, not from the future)
([validation](../validation/temporal.md)).

## 10. Signals that peek, and same-bar fills

Two more timing faults hide inside the backtest code itself. A signal can use later bars without anyone noticing
(a centred moving average, a z-score over the whole sample, a `shift(-1)`), and a backtest can multiply a
position by the return of the bar it was decided on. `lilavati.core.backtest_timing` checks the first by
recomputing the signal on data cut off at bar t and comparing its value at t; it avoids the second by applying
each position to the next bar's return. Walk-forward splits train only on the past, with labels that reach
into the test block purged:

```python
import numpy as np
import pandas as pd

from lilavati.core.backtest_timing import check_signal_causality, lagged_strategy_returns, walk_forward_splits
from overfit_lab import market

returns = pd.Series(market(seed=7))  # 1,120 daily returns of a random walk
prices = 100 * np.exp(returns.cumsum())

trailing = lambda p: np.sign(p - p.rolling(20).mean())  # noqa: E731  above its past 20-day average
centred = lambda p: np.sign(p - p.rolling(21, center=True).mean())  # noqa: E731  ... of the 10 days either side
for name, fn in (("trailing", trailing), ("centred", centred)):
    report = check_signal_causality(fn, prices, min_history=30)
    position = fn(prices).fillna(0).to_numpy()
    honest = lagged_strategy_returns(position, returns)  # trade at the next bar
    same_bar = lagged_strategy_returns(position, returns, lag=0, allow_same_bar=True)
    sharpe = lambda r: np.nanmean(r) / np.nanstd(r) * np.sqrt(252)  # noqa: E731
    print(f"{name:8s} causal {report.causal!s:5s} ({len(report.leaking_bars)} of {len(report.checked_bars)} bars "
          f"changed); Sharpe next bar {sharpe(honest):5.2f}, same bar {sharpe(same_bar):5.2f}")

splits = walk_forward_splits(np.arange(len(prices)), np.arange(len(prices)) + 10, n_splits=4, test_size=200,
                             max_train_size=500)
for s in splits:
    print(f"train {s.train[0]}-{s.train[-1]}, purged {len(s.purged)}, test {s.test[0]}-{s.test[-1]}")
```

```text
trailing causal True  (0 of 25 bars changed); Sharpe next bar  0.80, same bar  5.07
centred  causal False (24 of 25 bars changed); Sharpe next bar -4.24, same bar  4.19
train 0-309, purged 10, test 320-519
train 20-509, purged 10, test 520-719
train 220-709, purged 10, test 720-919
train 420-909, purged 10, test 920-1119
```

The honest trailing rule's 0.80 is noise: this is the random walk on which section 3's best rule reached 1.43.
Filling on the same bar turns it into 5.07. The centred rule fails the causality check at 24 of the 25
bars checked; its −4.24 is as meaningless as a +4.24 would be, and flipping its sign would make it look like a
discovery. The check samples bars, so it can miss a leak confined to bars it did not check: pass `bars=` for
the ones that matter. The walk-forward splits equal scikit-learn's `TimeSeriesSplit` when labels last one bar
([validation](../validation/financial_ml.md#backtest-timing-corebacktest_timingpy)); with ten-bar labels the ten
training labels before each test block are purged.

## 11. From an agent

The DSR and PBO are MCP tools on `lilavati-mcp-financial-ml` ([MCP setup](../mcp-setup.md)). The
call below reproduces the published worked example (López de Prado 2015, slides 13 and 14, from
Bailey and López de Prado 2014): a daily strategy with annualised Sharpe 2.5 after 100 trials, five
years of data, skewness −3 and kurtosis 10:

```python
import asyncio
import json

from fastmcp import Client

from lilavati.mcp_servers.financial_ml_server import mcp


async def ask() -> dict:
    async with Client(mcp) as client:  # in process; an agent connects to lilavati-mcp-financial-ml
        result = await client.call_tool("compute_deflated_sharpe_ratio", {
            "sharpe_ratio": 2.5, "n_obs": 1250, "n_trials": 100, "sharpe_ratio_variance": 0.5,
            "skewness": -3, "kurtosis": 10, "periods_per_year": 250})
        return json.loads(result.content[0].text)


d = asyncio.run(ask())
print(f"DSR {d['deflated_sharpe_ratio']:.4f}, SR0 {d['expected_max_sharpe_ratio']:.4f} (daily), "
      f"status: {d['validation']['status']}")
```

```text
DSR 0.9004, SR0 0.1132 (daily), status: reference-checked
```

## What can go wrong

- **Counting trials.** The DSR needs the number of *independent* trials (section 6). Correlated trials
  count for fewer; nothing in the data tells you how many, so state the number you used and why.
- **Units.** Sharpe ratios and their variance must be per observation, or pass `periods_per_year`.
  Kurtosis is raw: `scipy.stats.kurtosis` returns excess kurtosis unless `fisher=False`, and passing 0
  for a normal distribution raises an error (raw kurtosis is at least 1 + skewness²).
- **Rows not a multiple of the blocks.** CSCV needs equal blocks: 1,120 rows suit 16 blocks; drop rows
  yourself rather than let the code do it silently.
- **A trial with no variance.** A rule that never trades in one half has no Sharpe ratio there, and the
  code raises. (While building this, a variance computed from sums of squares came out as 1e-19 instead
  of 0 and slipped past the check; it is now computed from centred moments.)
- **A hit rate is not timing skill.** Judge forecasts by p₁ + p₂, not by the share of calls that were right: a
  forecaster who always says "up" in a rising market has a high hit rate and no information (section 8).
- **Returns net of fees, or in percent.** The timing regressions take per-period excess returns as decimals,
  gross of fees; a fee charged as a fixed share of assets lowers alpha by that share, and percent inputs
  rescale γ (Treynor-Mazuy's coefficient is per unit of x²).
- **Heteroskedastic by construction.** A timer's residual grows with the size of the market move, so the
  timing regressions default to robust (HC1) standard errors; autocorrelation-robust errors are not offered yet.
- **The latest figure is not the figure of the day.** A store that overwrites restated figures leaks them into
  every earlier date; keep each vintage with its filing date, and check values, not the dates an agent cites
  (section 9). While building this, the benchmark's TPI was found checking every fact against the latest cutoff
  of all cases, so a fact filed after its own case's cutoff passed; it now uses each case's cutoff.
- **Same-bar fills.** A position decided at a bar's close cannot earn that bar's return; `lagged_strategy_returns`
  refuses lag 0 unless asked, because on a random walk it turned a Sharpe ratio of 0.80 into 5.07 (section 10).
- **Labels that span a fold.** With long triple-barrier horizons, purging can leave a fold with no
  training data; the code raises instead of training on nothing.

## What this shows, and what it does not

- It shows that the best of many backtests can look significant on pure noise, and that both
  statistics flag it; and that PBO separates a planted effect from noise on average.
- It does not show that a low PBO proves a strategy works: PBO measures whether selection generalises
  across halves of one history, not whether the future resembles it.
- The DSR depends on the number of independent trials, which you have to estimate; a wrong count
  makes it too strict or too lenient (section 6).
- The timing tests separate timing from selection only under their models: two beta levels chosen on a
  forecast of the market's direction (Henriksson-Merton), or a beta that moves with the forecast return
  (Treynor-Mazuy). Options, leverage that varies for other reasons or a benchmark other than the market can
  look like timing.
- A single PBO estimate is noisy (0.125 to 0.877 on noise here); report it with the experiment
  design, and repeat where you can.

## Exercises

1. Count the trials honestly: drop the short rules (side −1) and recompute the DSR with N = 200. How
   does it compare with N = 400 in section 6?
2. Set `effect=0.1`. How often is the planted rule found in twenty seeds, and what happens to PBO?
3. Change `n_partitions` to 8 in `evaluate`. How many combinations are there, and does PBO change?
4. In section 7, raise `holding_horizon` to 30. Why does the number of purged labels rise?
5. In section 8, give the timer no skill (right 50% of the time in both kinds of month) and rerun with ten
   seeds. How often does each timing regression reject at 5%? Then let the picker hold beta 1.3 in months
   after a market rise (momentum in exposure, no forecast): what do the tests say?

## Using this with Claude Code and MCP

- **From an AI assistant:** the `lilavati-mcp-financial-ml` server's `compute_deflated_sharpe_ratio`
  and `estimate_probability_of_backtest_overfitting` tools take the statistics or the matrix of
  returns (one column per configuration tried) and return the DSR or the PBO, with each engine's
  validation status ([MCP setup](../mcp-setup.md)). Ask the assistant how many independent trials it
  assumed.
- **Contributing:** the [`lilavati-dev` skill](https://github.com/revendrat/lilavati/blob/main/.claude/skills/lilavati-dev/SKILL.md)
  holds the rules learned here (centred moments for variances; a statistic that needs a count of
  independent trials says so).

## For instructors

- **Discussion:** the DSR rejected a real effect in section 6. Is that a flaw of the DSR or of how the
  trials were counted? What would you report to an investment committee?
- **Lab:** each group designs its own family of rules (moving averages, breakouts, calendar rules), runs
  sections 3 to 5 on noise and on a planted effect, and reports PBO and DSR with the trial count it
  defends.
- **Assessment idea:** give students one impressive backtest and the list of everything that was tried;
  ask for the DSR, the PBO and a one-paragraph verdict.

## References

- Bailey, D. H. and López de Prado, M. (2014), "The deflated Sharpe ratio: correcting for selection
  bias, backtest overfitting and non-normality", *Journal of Portfolio Management* 40(5).
- Bailey, D. H., Borwein, J., López de Prado, M. and Zhu, Q. J. (2017), "The probability of backtest
  overfitting", *Journal of Computational Finance* 20(4).
- López de Prado, M. and Bailey, D. H. (2021), "The false strategy theorem", *American Mathematical
  Monthly* 128(9).
- López de Prado, M. (2018), *Advances in Financial Machine Learning*, Wiley, ch. 3, 7 and 12.
- López de Prado, M. (2015), "Advances in quantitative meta-strategies", conference slides.
- Henriksson, R. D. and Merton, R. C. (1981), "On market timing and investment performance part II:
  statistical procedures for evaluating forecasting skills", MIT Sloan School working paper 1202-81; published
  in *Journal of Business* 54(4), 513-533.
- Treynor, J. and Mazuy, F. (1966), "Can mutual funds outguess the market?", *Harvard Business Review* 44
  (July-August), 131-136, as cited by Henriksson and Merton (1981).
