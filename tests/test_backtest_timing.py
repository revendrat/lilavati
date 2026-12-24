"""Input checks for core/backtest_timing.py (behaviour is checked in tests/reference)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from lilavati.core.backtest_timing import (
    check_signal_causality,
    lagged_strategy_returns,
    walk_forward_splits,
)


def test_walk_forward_input_checks():
    with pytest.raises(ValueError, match="sorted"):
        walk_forward_splits([3, 1, 2], n_splits=1)
    with pytest.raises(ValueError, match="n_splits"):
        walk_forward_splits(np.arange(10), n_splits=0)
    with pytest.raises(ValueError, match="no training data"):
        walk_forward_splits(np.arange(10), n_splits=3, test_size=3, gap=1)
    with pytest.raises(ValueError, match="end at or after"):
        walk_forward_splits(np.arange(5), np.arange(5) - 1, n_splits=1)


def test_causality_input_checks():
    with pytest.raises(ValueError, match="two rows"):
        check_signal_causality(lambda d: d, np.array([1.0]))
    with pytest.raises(ValueError, match="outside"):
        check_signal_causality(lambda d: d, np.arange(5.0), bars=[5])
    with pytest.raises(ValueError, match="returned 4 rows"):
        check_signal_causality(lambda d: np.ones(4), np.arange(5.0), bars=[2])
    with pytest.raises(ValueError, match="min_history"):
        check_signal_causality(lambda d: d, np.arange(5.0), min_history=10)


def test_causality_on_plain_arrays():
    data = np.arange(50.0)
    assert check_signal_causality(lambda d: np.cumsum(d), data).causal
    assert not check_signal_causality(lambda d: d - d.mean(), data).causal
    report = check_signal_causality(lambda d: pd.Series(d).rolling(3).mean(), data, n_bars=5)
    assert report.checked_bars == [1, 13, 24, 36, 48]


def test_lagged_returns_input_checks():
    with pytest.raises(ValueError, match="equal length"):
        lagged_strategy_returns([1.0], [0.1, 0.2])
    with pytest.raises(ValueError, match="leaves no returns"):
        lagged_strategy_returns([1.0, 1.0], [0.1, 0.2], lag=2)
