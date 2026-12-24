# Timing tests

"Timing" covers five separate questions about a strategy, a fund or an agent. This page says which question
each Līlāvatī feature answers, how far it is checked and where to try it. Status as of 25 December 2026; the
plan and the open items are in [TODO.md](https://github.com/revendrat/lilavati/blob/main/TODO.md) ("Timing
tests").

| Question | What exists | Checked against | Status | Try it |
| :--- | :--- | :--- | :--- | :--- |
| 1. Did a fund manager time the market? | `core/market_timing.py`: Treynor-Mazuy and Henriksson-Merton regressions on returns; Henriksson-Merton's nonparametric test when the forecasts are recorded | Henriksson and Merton (1981): all 27 critical values of their Tables II.1-II.3; OLS and robust standard errors in exact arithmetic; simulated timers | ✅ [reference-checked](validation/market_timing.md) | [Tutorial 09](tutorials/09_is_this_backtest_real.md), section 8 |
| 2. Did the backtest or agent use only what was public on the day? | `core/temporal.py`: a bi-temporal store that keeps every restatement as a vintage; `detect_look_ahead` checks the values used against what was filed by the date; the benchmark's Temporal Purity Index checks the filing dates agents cite, each against its own case's cutoff | the definitions, on a synthetic corpus with restatements | 🟡 [not reference-checked](validation/temporal.md) | [Tutorial 09](tutorials/09_is_this_backtest_real.md), section 9 |
| 3. Do the backtest's signals and fills use later bars? | `core/backtest_timing.py`: walk-forward splits with purged labels; a check that a signal does not change when later bars are removed; strategy returns lagged one bar | walk-forward splits equal scikit-learn's `TimeSeriesSplit` for one-bar labels (135 settings); purging and the check against their definitions | 🟡 [not reference-checked](validation/financial_ml.md#backtest-timing-corebacktest_timingpy) | [Tutorial 09](tutorials/09_is_this_backtest_real.md), sections 7 and 10 |
| 4. How long do the engines and tools take? | `scripts/benchmark_latency.py` (run by hand) | n/a | 🗺️ not in CI or the results manifest yet | n/a |
| 5. How did prices react to an event? | nothing yet (abnormal and cumulative abnormal returns) | n/a | 🗺️ planned | n/a |

## Which one do I need?

- **You are judging a fund's track record**: question 1. Use the regressions when you have only returns; when
  the manager's calls are recorded, the nonparametric test needs no model of returns. Judge forecasts by
  p₁ + p₂ (the shares of down and up periods called correctly), not by the hit rate: a forecaster who always says
  "up" in a rising market has a high hit rate and no information.
- **You are reviewing a backtest**: questions 2 and 3, then the selection statistics in the same tutorial (the
  Deflated Sharpe Ratio and the probability of backtest overfitting). Check the data first (restatements and
  filing dates), then the code (signals that peek, same-bar fills), then the search (how many rules were tried).
- **You are evaluating an agent on historical cases**: question 2. The benchmark's TPI reads the filing dates
  the agent cites; `detect_look_ahead` reads the values, so it also catches a restated figure cited with the
  original filing's date.

## What these checks do not cover

- The timing regressions separate timing from stock selection only under their models (two beta levels chosen on
  a forecast of direction, or a beta that moves with the forecast); options, leverage changed for other reasons
  or another benchmark can look like timing. Standard errors are heteroskedasticity-robust, not
  autocorrelation-robust.
- The look-ahead check knows only the vintages in the store; no real restatement data set (SEC amendments,
  ALFRED) is loaded yet, and the benchmark's TPI does not use the value check until the poisoned-corpus track
  (roadmap 7.15) exists.
- The causality check samples bars, so it can miss a leak confined to bars it did not check; pass `bars=` for
  the ones that matter.
- None of these is an MCP tool yet; call them from Python.

## Waiting on the maintainer

- Latency (question 4): a CI job, or a stored run in `results/` with its manifest entry; either changes CI or
  the published evidence, so it is the maintainer's decision.
- Event studies (question 5): a source we may read. MacKinlay (1997) is for AEA members only and SSRN refuses
  automated access to Kothari and Warner's working paper; a copy downloaded by hand into the git-ignored
  `data/raw/` would unblock it.
- Purged K-fold and combinatorial purged CV against López de Prado's code or skfolio: a licence check and a
  test-only dependency.
- Treynor and Mazuy (1966) has not been read (the HBR archive is closed); the specification is taken from
  Henriksson and Merton's description.

## References

- Henriksson, R. D. and Merton, R. C. (1981), "On market timing and investment performance part II:
  statistical procedures for evaluating forecasting skills", MIT Sloan School working paper 1202-81; published
  in *Journal of Business* 54(4), 513-533.
- Treynor, J. and Mazuy, F. (1966), "Can mutual funds outguess the market?", *Harvard Business Review* 44
  (July-August), 131-136, as cited by Henriksson and Merton (1981).
- López de Prado, M. (2018), *Advances in Financial Machine Learning*, Wiley, ch. 7 and 12.
