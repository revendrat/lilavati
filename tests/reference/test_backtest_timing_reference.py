"""Reference checks for core/backtest_timing.py.

References:
- scikit-learn's ``TimeSeriesSplit`` (an independent implementation of expanding and rolling walk-forward splits
  with a gap): with one-bar labels the splits must be identical.
- The purging rule written out by hand on small label sets (a label decided at bar i + 3 for an entry at bar i).
- Signals whose causality is known by construction: trailing moving averages, exponential smoothing and expanding
  z-scores use only the past; centred windows, full-sample z-scores and backward shifts use the future.
"""

from __future__ import annotations

import itertools

import numpy as np
import pandas as pd
import pytest
from sklearn.model_selection import TimeSeriesSplit

from lilavati.core.backtest_timing import (
    check_signal_causality,
    lagged_strategy_returns,
    walk_forward_splits,
)


def _sklearn(n, n_splits, test_size, max_train_size, gap):
    try:
        return [(tr.tolist(), te.tolist()) for tr, te in TimeSeriesSplit(
            n_splits=n_splits, test_size=test_size, max_train_size=max_train_size, gap=gap).split(np.zeros(n))]
    except ValueError:
        return None


GRID = list(itertools.product((12, 57, 100), (2, 3, 5), (None, 3, 7), (None, 5, 15), (0, 2)))


@pytest.mark.parametrize(("n", "n_splits", "test_size", "max_train_size", "gap"), GRID)
def test_walk_forward_equals_sklearn_for_one_bar_labels(n, n_splits, test_size, max_train_size, gap):
    if n_splits == 1:
        pytest.skip("TimeSeriesSplit requires n_splits >= 2; one split is checked by hand below")
    expected = _sklearn(n, n_splits, test_size, max_train_size, gap)
    if expected is None or any(len(tr) == 0 for tr, _ in expected):
        with pytest.raises(ValueError):
            walk_forward_splits(np.arange(n), n_splits=n_splits, test_size=test_size,
                                max_train_size=max_train_size, gap=gap)
        return
    got = walk_forward_splits(np.arange(n), n_splits=n_splits, test_size=test_size, max_train_size=max_train_size,
                              gap=gap)
    assert [(s.train, s.test) for s in got] == expected
    assert all(s.purged == [] for s in got)


def test_a_single_split_by_hand():
    (only,) = walk_forward_splits(np.arange(10), n_splits=1, test_size=3, max_train_size=4, gap=1)
    assert (only.train, only.test) == ([2, 3, 4, 5], [7, 8, 9])
    (default,) = walk_forward_splits(np.arange(10), n_splits=1)  # test size 10 // 2
    assert (default.train, default.test) == ([0, 1, 2, 3, 4], [5, 6, 7, 8, 9])


def test_purging_drops_labels_that_reach_the_test_block():
    # Entry at bar i, label decided at bar i + 3. The first test block starts at bar 12 (n = 20, 2 blocks of 4).
    start = np.arange(20)
    end = start + 3
    first, second = walk_forward_splits(start, end, n_splits=2, test_size=4)
    assert first.test == [12, 13, 14, 15]
    assert first.purged == [9, 10, 11]  # labels ending at 12, 13 and 14 reach the test block
    assert first.train == list(range(9))
    assert second.purged == [13, 14, 15]
    assert second.train == list(range(13))  # earlier test bars train later splits


def test_purging_with_dates_and_a_rolling_window():
    start = np.arange("2024-01-01", "2024-01-21", dtype="datetime64[D]")
    end = start + np.timedelta64(2, "D")
    splits = walk_forward_splits(start, end, n_splits=2, test_size=5, max_train_size=6)
    assert splits[0].test == [10, 11, 12, 13, 14]
    assert (splits[0].train, splits[0].purged) == ([4, 5, 6, 7], [8, 9])
    assert (splits[1].train, splits[1].purged) == ([9, 10, 11, 12], [13, 14])


def test_purging_can_empty_a_split():
    with pytest.raises(ValueError, match="no training observations"):
        walk_forward_splits(np.arange(10), np.arange(10) + 20, n_splits=2, test_size=2)


# ------------------------------------------------------------------------------------------------ causality

PRICES = pd.Series(100 * np.exp(np.cumsum(np.random.default_rng(1).normal(0, 0.01, 300))))


@pytest.mark.parametrize(("name", "fn"), [
    ("trailing mean", lambda p: p.rolling(20).mean()),
    ("exponential smoothing", lambda p: p.ewm(span=10, adjust=False).mean()),
    ("expanding z-score", lambda p: (p - p.expanding().mean()) / p.expanding().std()),
    ("momentum sign", lambda p: np.sign(p.pct_change(5))),
])
def test_causal_signals_pass(name, fn):
    report = check_signal_causality(fn, PRICES, n_bars=40, min_history=1)
    assert report.causal and report.leaking_bars == [] and report.max_abs_difference == 0.0


@pytest.mark.parametrize(("name", "fn"), [
    ("centred mean", lambda p: p.rolling(21, center=True).mean()),
    ("full-sample z-score", lambda p: (p - p.mean()) / p.std()),
    ("tomorrow's return", lambda p: p.pct_change().shift(-1)),
])
def test_signals_that_use_the_future_are_caught(name, fn):
    report = check_signal_causality(fn, PRICES, n_bars=40, min_history=30)
    assert not report.causal
    assert report.max_abs_difference > 0.0


def test_a_leak_at_one_bar_is_caught_only_if_that_bar_is_checked():
    def leaky(p):
        out = p.rolling(5).mean().to_numpy().copy()
        if len(p) == len(PRICES):  # computed on all the data, bar 101 sees the last price
            out[101] = p.iloc[-1]
        return out

    assert check_signal_causality(leaky, PRICES, bars=[50, 100, 150]).causal
    assert check_signal_causality(leaky, PRICES, bars=[101]).leaking_bars == [101]


def test_a_value_that_appears_only_with_future_data_is_a_change():
    def appears(p):
        out = np.full(len(p), np.nan)
        if len(p) > 200:
            out[150] = 1.0
        return out

    assert check_signal_causality(appears, PRICES, bars=[150]).leaking_bars == [150]


def test_frames_with_several_columns():
    frame = pd.DataFrame({"close": PRICES, "volume": np.arange(len(PRICES), dtype=float)})
    causal = check_signal_causality(lambda d: d["close"].rolling(10).mean() / d["volume"].rolling(10).mean(), frame)
    leaky = check_signal_causality(lambda d: d["close"] / d["volume"].max(), frame)
    assert causal.causal and not leaky.causal


# ------------------------------------------------------------------------------------------------ lagged returns


def test_lagged_returns_by_hand():
    positions = [1.0, -1.0, 0.5, 0.0]
    returns = [0.0, 0.02, -0.01, 0.03]
    out = lagged_strategy_returns(positions, returns)
    assert np.isnan(out[0])
    assert out[1:].tolist() == [1.0 * 0.02, -1.0 * -0.01, 0.5 * 0.03]
    two = lagged_strategy_returns(positions, returns, lag=2)
    assert np.isnan(two[:2]).all() and two[2:].tolist() == [1.0 * -0.01, -1.0 * 0.03]


def test_same_bar_is_refused_unless_asked_for():
    with pytest.raises(ValueError, match="look-ahead"):
        lagged_strategy_returns([1.0, 1.0], [0.01, 0.02], lag=0)
    assert lagged_strategy_returns([1.0, -1.0], [0.01, 0.02], lag=0, allow_same_bar=True).tolist() == [0.01, -0.02]


def test_same_bar_execution_makes_a_momentum_rule_look_perfect():
    """Long after an up bar, short after a down bar: on a random walk it has no edge when it trades at the next
    bar, but earning the return of the bar it reacted to gains |r| on every bar."""
    r = PRICES.pct_change().to_numpy()
    positions = np.sign(np.nan_to_num(r))
    honest = lagged_strategy_returns(positions, r)
    same_bar = lagged_strategy_returns(positions, r, lag=0, allow_same_bar=True)
    assert np.nanmin(same_bar) >= 0 and np.nanmean(same_bar) > 0.005
    assert abs(np.nanmean(honest)) < 3 * np.nanstd(honest) / np.sqrt(np.isfinite(honest).sum())
