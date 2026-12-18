"""XNPV and XIRR against Excel's documented examples, exact arithmetic and an independent polynomial root finder.

References:
- Microsoft, "XNPV function" (support.microsoft.com, read 2026-12-19): cash flows -10,000 on 1 Jan 2008,
  2,750 on 1 Mar 2008, 4,250 on 30 Oct 2008, 3,250 on 15 Feb 2009, 2,750 on 1 Apr 2009;
  =XNPV(.09, A2:A6, B2:B6) prints $2,086.65; "All succeeded payments are discounted based on a 365-day year."
- Microsoft, "XIRR function" (same date): the same cash flows; =XIRR(A3:A7, B3:B7, 0.1) is described as
  "0.373362535 or 37.34%"; XIRR "cycles through the calculation until the result is accurate within
  0.000001 percent" (1e-8 as a decimal), so the printed value is compared within 1e-8.
- The definition XNPV(r) = sum values[i] (1 + r) ** -(days_i / 365), evaluated in 60-digit ``decimal`` on the
  exact binary value of each float input; the exact XIRR is found by bisection in the same arithmetic.
- For cash flows exactly 365 days apart, XIRR is the ordinary IRR: the positive root x = 1/(1 + r) of the
  polynomial sum a_k x**k, found here by NumPy's companion-matrix eigenvalues (``np.roots``), a different
  method from the engine's bracketed Brent search.

Run as a script to print the figures quoted in docs/validation/corporate_finance.md.
"""

from __future__ import annotations

import random
from datetime import date, datetime, timedelta
from decimal import Decimal, localcontext
from fractions import Fraction

import numpy as np
import pytest

from lilavati.core.corporate_finance import count_sign_changes, xirr, xnpv
from lilavati.core.daycount import DayCount

EXCEL_VALUES = [-10000.0, 2750.0, 4250.0, 3250.0, 2750.0]
EXCEL_DATES = [date(2008, 1, 1), date(2008, 3, 1), date(2008, 10, 30), date(2009, 2, 15), date(2009, 4, 1)]
EXCEL_XNPV_AT_9 = 2086.65  # printed, to the cent
EXCEL_XIRR = 0.373362535  # printed, accurate within 1e-8 by Excel's own statement
EXCEL_TOLERANCE = 1e-8


def exact_terms(rate: float | Decimal, values: list[float], dates: list[date]) -> list[Decimal]:
    """Each discounted flow, values[i] (1 + rate) ** -(days_i / 365), in 60-digit arithmetic."""
    with localcontext() as ctx:
        ctx.prec = 60
        log_growth = (Decimal(1) + Decimal(rate)).ln()
        return [Decimal(v) * (-(Decimal((d - dates[0]).days) / Decimal(365)) * log_growth).exp()
                for v, d in zip(values, dates, strict=True)]


def exact_xnpv(rate: float | Decimal, values: list[float], dates: list[date]) -> Decimal:
    with localcontext() as ctx:
        ctx.prec = 60
        return sum(exact_terms(rate, values, dates), Decimal(0))


def xnpv_error(rate: float, values: list[float], dates: list[date]) -> Decimal:
    """|engine - exact| over the sum of the absolute discounted flows (the size of what is summed)."""
    with localcontext() as ctx:
        ctx.prec = 60
        terms = exact_terms(rate, values, dates)
        return abs(Decimal(xnpv(rate, values, dates)) - sum(terms, Decimal(0))) / sum(abs(x) for x in terms)


def exact_xirr(values: list[float], dates: list[date], low: float, high: float) -> Decimal:
    """Bisection in 60-digit arithmetic between rates where XNPV has opposite signs."""
    with localcontext() as ctx:
        ctx.prec = 60
        lo, hi = Decimal(low), Decimal(high)
        f_lo = exact_xnpv(lo, values, dates)
        assert (f_lo > 0) != (exact_xnpv(hi, values, dates) > 0)
        for _ in range(150):
            mid = (lo + hi) / 2
            f_mid = exact_xnpv(mid, values, dates)
            if (f_mid > 0) == (f_lo > 0):
                lo, f_lo = mid, f_mid
            else:
                hi = mid
        return (lo + hi) / 2


def random_investment(rng: random.Random) -> tuple[list[float], list[date]]:
    """One or more payments, then receipts later: one sign change, so exactly one XIRR."""
    start = date(2000, 1, 1) + timedelta(days=rng.randrange(0, 9000))
    n_out, n_in = rng.randint(1, 3), rng.randint(1, 12)
    days = sorted(rng.sample(range(1, 30 * 365), n_out + n_in - 1))
    out_days = [0] + days[: n_out - 1]
    in_days = days[n_out - 1:]
    values = [-rng.uniform(1e3, 1e6) for _ in out_days] + [rng.uniform(1e2, 5e5) for _ in in_days]
    dates = [start + timedelta(days=k) for k in out_days + in_days]
    return values, dates


def test_excel_xnpv_example() -> None:
    assert round(xnpv(0.09, EXCEL_VALUES, EXCEL_DATES), 2) == EXCEL_XNPV_AT_9


def test_excel_xirr_example() -> None:
    result = xirr(EXCEL_VALUES, EXCEL_DATES)
    assert result.unique and result.sign_changes == 1 and result.note is None
    assert abs(result.rate - EXCEL_XIRR) <= EXCEL_TOLERANCE
    truth = exact_xirr(EXCEL_VALUES, EXCEL_DATES, 0.3, 0.4)
    assert abs(Decimal(result.rate) - truth) < Decimal("1e-14")
    assert abs(result.xnpv_at_rate) < 1e-9 * sum(abs(v) for v in EXCEL_VALUES)


def test_xnpv_matches_exact_arithmetic() -> None:
    rng = random.Random(2026)
    for _ in range(300):
        values, dates = random_investment(rng)
        rate = rng.uniform(-0.5, 1.0)
        assert xnpv_error(rate, values, dates) < Decimal("1e-14")


def test_xirr_matches_exact_root() -> None:
    rng = random.Random(7)
    for _ in range(60):
        values, dates = random_investment(rng)
        result = xirr(values, dates)
        assert result.unique
        step = 1e-6 * max(1.0, abs(result.rate))
        truth = exact_xirr(values, dates, result.rate - step, result.rate + step)
        assert abs(Decimal(result.rate) - truth) <= Decimal("1e-12") * max(Decimal(1), abs(truth))


def test_xirr_equals_polynomial_irr_for_annual_flows() -> None:
    rng = random.Random(11)
    start = date(2010, 6, 30)
    for _ in range(100):
        n = rng.randint(2, 15)
        values = [-rng.uniform(1e3, 1e5)] + [rng.uniform(0.0, 3e4) for _ in range(n)]
        if sum(values[1:]) == 0.0:
            continue
        dates = [start + timedelta(days=365 * k) for k in range(n + 1)]
        # sum a_k x**k = 0 with x = 1/(1+r); np.roots wants the highest power first
        roots = np.roots(values[::-1])
        positive = [z.real for z in roots if abs(z.imag) < 1e-9 and z.real > 0]
        assert len(positive) == 1  # one sign change: Descartes
        expected = 1.0 / positive[0] - 1.0
        assert abs(xirr(values, dates).rate - expected) < 1e-9 * max(1.0, abs(expected))


def test_two_rates_are_reported_not_picked() -> None:
    # -100 + 230 x - 132 x**2 = -132 (x - 1/1.1)(x - 1/1.2): IRRs of exactly 10% and 20%
    for x in (Fraction(10, 11), Fraction(5, 6)):
        assert -100 + 230 * x - 132 * x**2 == 0
    dates = [date(2020, 1, 1) + timedelta(days=365 * k) for k in range(3)]
    values = [-100.0, 230.0, -132.0]
    assert count_sign_changes(values, dates) == 2
    with pytest.raises(ValueError, match=r"not unique") as info:
        xirr(values, dates)
    assert "0.1, 0.2" in str(info.value)
    low = xirr(values, dates, bracket=(0.0, 0.15))
    high = xirr(values, dates, bracket=(0.15, 0.3))
    assert abs(low.rate - 0.1) < 1e-14 and abs(high.rate - 0.2) < 1e-14
    assert not high.unique and high.note is not None


def test_no_rate_when_xnpv_never_crosses_zero() -> None:
    # -100 + 100 x - 100 x**2 < 0 for every x (discriminant 100**2 - 4 * 100**2 < 0), despite two sign changes
    dates = [date(2020, 1, 1) + timedelta(days=365 * k) for k in range(3)]
    with pytest.raises(ValueError, match=r"no rate"):
        xirr([-100.0, 100.0, -100.0], dates)


def test_no_sign_change_raises() -> None:
    with pytest.raises(ValueError, match=r"never change"):
        xirr([100.0, 50.0, 25.0], EXCEL_DATES[:3])
    with pytest.raises(ValueError, match=r"never change"):
        xirr([-100.0, 0.0], EXCEL_DATES[:2])


def test_single_sign_change_means_unique_even_with_a_later_payment_on_the_same_day() -> None:
    d0, d1 = date(2021, 1, 1), date(2022, 1, 1)
    values, dates = [-100.0, 200.0, -50.0], [d0, d1, d1]  # netted: -100 then +150
    assert count_sign_changes(values, dates) == 1
    result = xirr(values, dates)
    assert result.unique and abs(result.rate - 0.5) < 1e-14


def test_order_of_later_flows_does_not_matter() -> None:
    order = [0, 3, 1, 4, 2]
    values = [EXCEL_VALUES[i] for i in order]
    dates = [EXCEL_DATES[i] for i in order]
    assert xnpv(0.09, values, dates) == pytest.approx(xnpv(0.09, EXCEL_VALUES, EXCEL_DATES), rel=1e-15)
    assert xirr(values, dates).rate == pytest.approx(xirr(EXCEL_VALUES, EXCEL_DATES).rate, rel=1e-13)


def test_day_count_is_used() -> None:
    d0 = date(2024, 1, 1)
    d1 = d0 + timedelta(days=360)
    assert xnpv(0.05, [-100.0, 110.0], [d0, d1], convention=DayCount.ACT_360) == pytest.approx(
        -100.0 + 110.0 / 1.05, rel=1e-15)
    assert xnpv(0.05, [-100.0, 110.0], [d0, d1]) == pytest.approx(-100.0 + 110.0 / 1.05 ** (360 / 365), rel=1e-15)


@pytest.mark.parametrize(
    ("values", "dates", "match"),
    [
        ([-100.0, 110.0], [date(2024, 1, 1)], "same length"),
        ([-100.0], [date(2024, 1, 1)], "at least two"),
        ([-100.0, float("nan")], [date(2024, 1, 1), date(2025, 1, 1)], "finite"),
        ([-100.0, 110.0], [date(2024, 1, 1), date(2023, 12, 31)], "before the first date"),
    ],
)
def test_invalid_inputs(values: list[float], dates: list[date], match: str) -> None:
    with pytest.raises(ValueError, match=match):
        xnpv(0.05, values, dates)
    with pytest.raises(ValueError, match=match):
        xirr(values, dates)


def test_invalid_rates_and_brackets() -> None:
    with pytest.raises(ValueError, match="greater than -1"):
        xnpv(-1.0, EXCEL_VALUES, EXCEL_DATES)
    with pytest.raises(ValueError, match="finite"):
        xnpv(float("inf"), EXCEL_VALUES, EXCEL_DATES)
    with pytest.raises(ValueError, match="same sign"):
        xirr(EXCEL_VALUES, EXCEL_DATES, bracket=(0.5, 0.9))
    with pytest.raises(ValueError, match="low < high"):
        xirr(EXCEL_VALUES, EXCEL_DATES, bracket=(0.4, 0.3))
    with pytest.raises(TypeError):
        xnpv(0.05, [-100.0, 110.0], [datetime(2024, 1, 1), datetime(2025, 1, 1)])  # type: ignore[list-item]


def test_rate_outside_the_search_range_is_not_returned() -> None:
    # a 100,000-fold return in one year: r = 99,999, above the default range's 10,000
    dates = [date(2024, 1, 1), date(2024, 12, 31)]
    with pytest.raises(ValueError, match="outside it"):
        xirr([-1.0, 1e5], dates)
    assert xirr([-1.0, 1e5], dates, bracket=(1e4, 1e6)).rate == pytest.approx(99_999.0, rel=1e-12)  # 365 days: t = 1


def test_a_point_that_is_not_a_root_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    import lilavati.core.corporate_finance as cf

    # a root finder that stops at the left end of its bracket, where XNPV is not zero
    monkeypatch.setattr(cf, "brentq", lambda f, a, b, **kwargs: a)
    with pytest.raises(ValueError, match="residual"):
        cf.xirr(EXCEL_VALUES, EXCEL_DATES)


if __name__ == "__main__":
    print(f"Excel XNPV at 9%: {xnpv(0.09, EXCEL_VALUES, EXCEL_DATES)!r} (printed 2,086.65)")
    r = xirr(EXCEL_VALUES, EXCEL_DATES)
    truth = exact_xirr(EXCEL_VALUES, EXCEL_DATES, 0.3, 0.4)
    print(f"Excel XIRR: engine {r.rate!r}, exact {truth:.20f}, Excel printed {EXCEL_XIRR}")
    print(f"  engine - exact = {float(Decimal(r.rate) - truth):.3e}; Excel - exact = {float(Decimal(EXCEL_XIRR) - truth):.3e}")
    rng = random.Random(2026)
    worst_npv = Decimal(0)
    for _ in range(300):
        values, dates = random_investment(rng)
        rate = rng.uniform(-0.5, 1.0)
        worst_npv = max(worst_npv, xnpv_error(rate, values, dates))
    print(f"XNPV, 300 random cases: worst error / sum of |discounted flows| = {float(worst_npv):.2e}")
    rng = random.Random(7)
    worst_irr = Decimal(0)
    for _ in range(60):
        values, dates = random_investment(rng)
        res = xirr(values, dates)
        step = 1e-6 * max(1.0, abs(res.rate))
        t = exact_xirr(values, dates, res.rate - step, res.rate + step)
        worst_irr = max(worst_irr, abs(Decimal(res.rate) - t) / max(Decimal(1), abs(t)))
    print(f"XIRR, 60 random cases: worst error = {float(worst_irr):.2e}")
    rng = random.Random(11)
    worst_poly, cases = 0.0, 0
    start = date(2010, 6, 30)
    for _ in range(100):
        n = rng.randint(2, 15)
        values = [-rng.uniform(1e3, 1e5)] + [rng.uniform(0.0, 3e4) for _ in range(n)]
        dates = [start + timedelta(days=365 * k) for k in range(n + 1)]
        roots = np.roots(values[::-1])
        x = [z.real for z in roots if abs(z.imag) < 1e-9 and z.real > 0][0]
        worst_poly = max(worst_poly, abs(xirr(values, dates).rate - (1 / x - 1)) / max(1.0, abs(1 / x - 1)))
        cases += 1
    print(f"XIRR vs np.roots, {cases} annual cases: worst difference = {worst_poly:.2e}")
