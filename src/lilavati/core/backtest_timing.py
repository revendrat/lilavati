"""Backtest timing: walk-forward splits, a check that a signal does not use future data, lagged returns.

Three checks on *when* a backtest uses data:

- ``walk_forward_splits``: train on the past, test on the next block, roll forward. Expanding windows (all past
  observations) or rolling windows (``max_train_size``), with ``gap`` observations dropped before each test
  block, as in scikit-learn's ``TimeSeriesSplit``; in addition, training labels that end inside or after the
  test block's first label start are purged (a label decided at bar 15 used prices up to bar 15). With one-bar
  labels and no gap the splits equal ``TimeSeriesSplit``'s.
- ``check_signal_causality``: recompute a signal on the data truncated at bar t and compare its value at t with
  the value computed on all the data. A signal that uses later bars (a centred moving average, a z-score
  normalised over the whole sample, a value shifted backwards) changes when the future is cut off. The check
  samples bars; it can miss a leak that affects only bars it did not sample.
- ``lagged_strategy_returns``: the position decided at the close of bar t earns the asset's return from t to
  t + 1 (``lag`` = 1). Multiplying a position by the return of the bar it was computed on (``lag`` = 0) is the
  "same-bar" look-ahead and is refused unless asked for explicitly.

Conventions: positions are 0-based in input order; ``asset_returns[t]`` is the return from bar t - 1 to bar t
(decimal); a signal function takes the data up to some bar (rows are time) and returns one value per row.

Checks: docs/validation/financial_ml.md (backtest timing).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

import numpy as np
from pydantic import BaseModel, Field

from lilavati.core.backtest_overfitting import CVSplit, _check_int, _label_arrays


def walk_forward_splits(label_start: Sequence[Any], label_end: Sequence[Any] | None = None, *, n_splits: int,
                        test_size: int | None = None, max_train_size: int | None = None,
                        gap: int = 0) -> list[CVSplit]:
    """Walk-forward splits over observations sorted by time.

    ``label_start``/``label_end``: each observation's label interval, inclusive, sorted by start (numbers or
    numpy datetime64); ``label_end`` defaults to ``label_start`` (one-bar labels). The last ``n_splits`` blocks of
    ``test_size`` observations (default ``n // (n_splits + 1)``) are tested in order. For each, training is the
    observations before the block minus the ``gap`` just before it, at most the last ``max_train_size`` of them
    (rolling window; ``None`` expands), and then minus every training observation whose label ends at or after
    the first test label starts (``purged``). Raises if a split has no training observations left.
    """
    start, end = _label_arrays(label_start, label_start if label_end is None else label_end)
    n = len(start)
    n_splits = _check_int(n_splits, "n_splits", 1)
    gap = _check_int(gap, "gap", 0)
    size = n // (n_splits + 1) if test_size is None else _check_int(test_size, "test_size", 1)
    if size < 1:
        raise ValueError(f"{n} observations are too few for {n_splits} splits.")
    if max_train_size is not None:
        max_train_size = _check_int(max_train_size, "max_train_size", 1)
    first_test = n - n_splits * size
    if first_test - gap <= 0:
        raise ValueError(f"{n} observations leave no training data before the first test block "
                         f"({n_splits} blocks of {size}, gap {gap}).")
    out: list[CVSplit] = []
    for k in range(n_splits):
        lo = first_test + k * size
        test = np.arange(lo, lo + size)
        train_end = lo - gap
        train_start = 0 if max_train_size is None else max(0, train_end - max_train_size)
        window = np.arange(train_start, train_end)
        overlap = end[window] >= start[lo]
        train, purged = window[~overlap], window[overlap]
        if train.size == 0:
            raise ValueError(f"purging leaves no training observations in split {k}.")
        out.append(CVSplit(train=train.tolist(), test=test.tolist(), purged=purged.tolist()))
    return out


class CausalityReport(BaseModel):
    checked_bars: list[int]
    leaking_bars: list[int] = Field(description="bars whose value changed when later data was removed")
    max_abs_difference: float = Field(description="largest change at a checked bar (0.0 when causal)")
    causal: bool = Field(description="no checked bar changed; bars not checked are not covered")


def _values_at(signal: Any, t: int, rows: int, where: str) -> np.ndarray:
    arr = np.asarray(signal, dtype=np.float64)
    if arr.shape[0] != rows:
        raise ValueError(f"the signal function returned {arr.shape[0]} rows for {rows} input rows ({where}).")
    return np.atleast_1d(arr[t])


def check_signal_causality(signal_fn: Callable[[Any], Any], data: Any, *, bars: Sequence[int] | None = None,
                           n_bars: int = 25, min_history: int = 1, rtol: float = 1e-12) -> CausalityReport:
    """Check that ``signal_fn``'s value at bar t does not change when the data after t is removed.

    ``data`` is an array or DataFrame with time in rows; ``signal_fn(data[: t + 1])`` must return one value (or
    row) per input row. ``bars`` are the bars checked; by default ``n_bars`` evenly spaced bars from
    ``min_history`` to the last but one. Values are equal within ``rtol`` (relative, plus 1e-300 absolute);
    NaN equals NaN (a warm-up period is not a leak).
    """
    rows = len(data)
    if rows < 2:
        raise ValueError("need at least two rows of data.")
    if bars is None:
        n_bars = _check_int(n_bars, "n_bars", 1)
        lo, hi = _check_int(min_history, "min_history", 0), rows - 2
        if lo > hi:
            raise ValueError(f"min_history {min_history} leaves no bar to check in {rows} rows.")
        checked = sorted({int(round(v)) for v in np.linspace(lo, hi, min(n_bars, hi - lo + 1))})
    else:
        checked = sorted({_check_int(int(b), "bar", 0) for b in bars})
        if checked and checked[-1] >= rows:
            raise ValueError(f"bar {checked[-1]} is outside the {rows} rows of data.")
    full = signal_fn(data)
    leaking: list[int] = []
    worst = 0.0
    take = data.iloc if hasattr(data, "iloc") else data
    for t in checked:
        a = _values_at(full, t, rows, "all data")
        b = _values_at(signal_fn(take[: t + 1]), t, t + 1, f"data to bar {t}")
        both_nan = np.isnan(a) & np.isnan(b)
        diff = np.where(both_nan, 0.0, np.abs(a - b))
        diff = np.where(np.isnan(diff), np.inf, diff)  # NaN on one side only is a change
        scale = np.nan_to_num(np.fmax(np.abs(a), np.abs(b)), nan=0.0, posinf=np.inf)  # NaN must not hide a change
        if np.any(diff > rtol * scale + 1e-300):
            leaking.append(t)
        worst = max(worst, float(np.max(diff)))
    return CausalityReport(checked_bars=checked, leaking_bars=leaking, max_abs_difference=worst,
                           causal=not leaking)


def lagged_strategy_returns(positions: Sequence[float] | np.ndarray, asset_returns: Sequence[float] | np.ndarray,
                            *, lag: int = 1, allow_same_bar: bool = False) -> np.ndarray:
    """Strategy returns r_s[t] = positions[t - lag] x asset_returns[t]; the first ``lag`` values are NaN.

    ``positions[t]`` is decided with data up to the close of bar t; ``asset_returns[t]`` is the return from bar
    t - 1 to t. ``lag`` = 1 trades at the next bar; ``lag`` = 0 earns the return of the bar the position was
    decided on (look-ahead) and raises unless ``allow_same_bar`` is True.
    """
    pos = np.asarray(positions, dtype=np.float64)
    ret = np.asarray(asset_returns, dtype=np.float64)
    if pos.ndim != 1 or ret.ndim != 1 or pos.size != ret.size:
        raise ValueError("positions and asset_returns must be 1-D and of equal length.")
    lag = _check_int(lag, "lag", 0)
    if lag == 0 and not allow_same_bar:
        raise ValueError("lag 0 earns the return of the bar the position was decided on (look-ahead); pass "
                         "allow_same_bar=True only to show the effect.")
    if lag >= pos.size:
        raise ValueError(f"lag {lag} leaves no returns in {pos.size} bars.")
    out = np.full(pos.size, np.nan)
    out[lag:] = pos[: pos.size - lag] * ret[lag:]
    return out
