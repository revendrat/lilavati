"""Reference tests for the order-book snapshot (ExecutionEngine.analyze_lob_snapshot).

Sources:

* Cont, R., Kukanov, A. and Stoikov, S. (2014), "The Price Impact of Order Book Events", Journal of
  Financial Econometrics 12(1), 47-88; arXiv:1011.6402v3, section 2.1 (p. 4): the contribution of the
  n-th quote update to order-flow imbalance,
      e_n = 1{B_n >= B_{n-1}} q^B_n - 1{B_n <= B_{n-1}} q^B_{n-1}
            - 1{A_n <= A_{n-1}} q^A_n + 1{A_n >= A_{n-1}} q^A_{n-1},
  and the case rules stated in words there (bid up: e = q^B_n; bid unchanged: the change in size;
  bid down: e = -q^B_{n-1}; the ask side with the signs reversed). The paper has no numerical example,
  so the expected values below are worked from those rules, case by case, independently of the formula.
* Stoikov, S. (2018), "The micro-price: a high-frequency estimator of future prices", Quantitative
  Finance 18(12), 1959-1966, DOI 10.1080/14697688.2018.1489139; and the author's slides "The
  Micro-Price" (Gatheral 60 conference): mid price M = (P^b + P^a)/2, imbalance I = Q^b/(Q^b + Q^a),
  weighted mid-price M^w = I P^a + (1 - I) P^b. The engine's ``micro_price`` is M^w.
"""

from __future__ import annotations

import itertools

import pytest

from lilavati.core.execution import ExecutionEngine


def _ofi(prev: tuple[float, float, float, float], cur: tuple[float, float, float, float]) -> float:
    pb, pa, qb, qa = prev
    b, a, nb, na = cur
    return ExecutionEngine.analyze_lob_snapshot(
        best_bid=b, best_ask=a, bid_size=nb, ask_size=na,
        prev_best_bid=pb, prev_best_ask=pa, prev_bid_size=qb, prev_ask_size=qa,
    ).order_flow_imbalance


def _case_rules(prev: tuple[float, float, float, float], cur: tuple[float, float, float, float]) -> float:
    """Cont-Kukanov-Stoikov section 2.1, written as the paper's case analysis (not the indicator formula)."""
    pb, pa, qb, qa = prev
    b, a, nb, na = cur
    if b > pb:
        bid = nb  # a limit buy order inside the spread: the whole new queue is buying interest
    elif b == pb:
        bid = nb - qb  # same price: the change in the queue
    else:
        bid = -qb  # the best bid queue was depleted (or cancelled)
    if a < pa:
        ask = -na  # a limit sell order inside the spread
    elif a == pa:
        ask = -(na - qa)
    else:
        ask = qa  # the best ask queue was depleted
    return bid + ask


_PREV = (100.00, 100.02, 500.0, 400.0)


@pytest.mark.parametrize(
    ("bid", "ask"),
    list(itertools.product([99.99, 100.00, 100.01], [100.01, 100.02, 100.03]))[:-3]
    + [(100.01, 100.02), (100.01, 100.03), (100.01, 100.015)],
)
def test_ofi_matches_the_papers_case_rules_for_every_price_move(bid: float, ask: float) -> None:
    # All nine combinations of the bid and the ask moving down, staying or moving up (with the bid up,
    # the ask falls only to 100.015 so that the book stays uncrossed). New sizes differ from the old so that every term is visible.
    cur = (bid, ask, 650.0, 300.0)
    assert _ofi(_PREV, cur) == pytest.approx(_case_rules(_PREV, cur), abs=1e-12)


def test_ofi_worked_cases() -> None:
    # Unchanged prices: (650 - 500) - (300 - 400) = 250.
    assert _ofi(_PREV, (100.00, 100.02, 650.0, 300.0)) == 250.0
    # Bid ticks up with 120 shares, ask unchanged: +120 (new bid queue) - (300 - 400) = 220.
    assert _ofi(_PREV, (100.01, 100.02, 120.0, 300.0)) == 220.0
    # Bid queue depleted, bid falls to 99.99 with 800 shares; ask unchanged: -500 - (300 - 400) = -400.
    assert _ofi(_PREV, (99.99, 100.02, 800.0, 300.0)) == -400.0
    # Ask queue lifted, ask rises to 100.03 with 900 shares; bid unchanged: (650 - 500) + 400 = 550.
    assert _ofi(_PREV, (100.00, 100.03, 650.0, 900.0)) == 550.0
    # The old size-only proxy gave (120 - 500) - (300 - 400) = -280 for the bid tick-up: the wrong sign.


def test_ofi_is_additive_over_updates() -> None:
    # OFI over an interval is the sum of e_n over its updates (section 2.1); the sum telescopes at
    # unchanged prices to the net change in queue sizes.
    q = [(100.00, 100.02, 500.0, 400.0), (100.00, 100.02, 520.0, 380.0), (100.00, 100.02, 610.0, 410.0)]
    total = sum(_ofi(q[i], q[i + 1]) for i in range(2))
    assert total == pytest.approx((610 - 500) - (410 - 400), abs=1e-12)


def test_weighted_mid_and_imbalance_follow_stoikov() -> None:
    m = ExecutionEngine.analyze_lob_snapshot(best_bid=32.17, best_ask=32.18, bid_size=9.0, ask_size=1.0)
    i = 9.0 / 10.0
    assert m.queue_imbalance == pytest.approx(i, rel=1e-15)
    assert m.mid_price == pytest.approx((32.17 + 32.18) / 2, rel=1e-15)
    assert m.micro_price == pytest.approx(i * 32.18 + (1 - i) * 32.17, rel=1e-15)
    assert m.micro_price == pytest.approx(32.179, abs=1e-12)
    # Limiting cases: equal queues give the mid; the weighted mid lies inside the spread.
    eq = ExecutionEngine.analyze_lob_snapshot(best_bid=10.0, best_ask=10.5, bid_size=7.0, ask_size=7.0)
    assert eq.micro_price == pytest.approx(eq.mid_price, rel=1e-15)
    assert 10.0 < eq.micro_price < 10.5


@pytest.mark.parametrize(("kwargs", "match"), [
    ({"prev_bid_size": 1.0, "prev_ask_size": 1.0}, "in full"),
    ({"prev_best_bid": 100.0}, "in full"),
    ({"prev_bid_size": 1.0, "prev_ask_size": 1.0, "prev_best_bid": 100.03, "prev_best_ask": 100.02}, "previous book"),
    ({"prev_bid_size": -1.0, "prev_ask_size": 1.0, "prev_best_bid": 100.0, "prev_best_ask": 100.02}, "positive"),
    ({"prev_bid_size": float("nan"), "prev_ask_size": 1.0, "prev_best_bid": 100.0, "prev_best_ask": 100.02}, "finite"),
])
def test_invalid_previous_quote_raises(kwargs: dict[str, float], match: str) -> None:
    with pytest.raises(ValueError, match=match):
        ExecutionEngine.analyze_lob_snapshot(best_bid=100.0, best_ask=100.02, bid_size=5.0, ask_size=5.0, **kwargs)
