"""Loan payments, DSCR, debt yield, breakeven ratio and LLCR against a supervisor's worked example and exact arithmetic.

References:
- Office of Thrift Supervision (January 2009), Examination Handbook section 210, Appendix A, "Financial
  Analysis", pp. 210A.1-210A.3 (read 2026-12-22 from comptrollerofthecurrency.gov): gross scheduled rent
  $1,000,000, operating expenses $256,000, NOI $694,000; a $6,300,000 first mortgage at 7.5%, 30 years
  amortised, "Annual Payments (Debt Service) = $528,606", "DSCR = NOI/TDS = 1.31"; breakeven
  "$784,606/$1,000,000 = 78.5%"; an 85% LTV loan of $7,650,000 with payment $641,879 and DSCR 1.08; that loan
  starting at 6.5% with payment $580,238 and DSCR 1.20, then at 9.5% after two years with payment $771,904
  and DSCR "90 percent"; NOI 10% lower at $624,600 with DSCR printed as 1.19.
- OCC (March 2022), Comptroller's Handbook: Commercial Real Estate Lending, version 2.0, p. 43: DSCR is "the
  NOI by the annual debt service requirements"; debt yield "dividing the NOI by the loan amount".
- Saudi Central Bank (2020), Guidelines on Management of Problem Loans, Appendix 2: LLCR = (present value of
  the cash flow available for debt service over the loan life + the debt reserve) / outstanding loan.
- The definitions in exact rational arithmetic (``fractions.Fraction``): an amortisation schedule run payment
  by payment, which ends at exactly zero, and the annuity identity (the present value of a loan's payments at
  the loan's rate is its principal).

Two printed figures are not reproduced, and the tests say why: $771,904 is the 30-year payment at 9.5% on the
original $7,650,000, ignoring the two years already paid (recast on the balance over the remaining 28 years
it is $763,960); and 624,600 / 528,606 is 1.1816, not the printed 1.19.

Run as a script to print the figures quoted in docs/validation/corporate_finance.md.
"""

from __future__ import annotations

import random
from decimal import Decimal
from fractions import Fraction

import pytest

from lilavati.core.corporate_finance import (
    breakeven_ratio,
    debt_yield,
    dscr,
    level_payment,
    llcr,
    remaining_balance,
)

NOI = 694_000.0


def annual_debt_service(principal: float, rate: float, years: float = 30) -> float:
    return 12 * level_payment(principal, rate, years)


def exact_schedule(principal: float, annual_rate: float, years: int, per_year: int) -> tuple[Fraction, list[Fraction]]:
    """Exact payment and the balance after each payment, from the float inputs' exact binary values."""
    p, i, n = Fraction(principal), Fraction(annual_rate) / per_year, years * per_year
    payment = p / n if i == 0 else p * i / (1 - (1 + i) ** -n)
    balances = [p]
    for _ in range(n):
        balances.append(balances[-1] * (1 + i) - payment)
    assert balances[-1] == 0  # the payment retires the loan exactly
    return payment, balances


def test_ots_example_as_printed() -> None:
    ds = annual_debt_service(6_300_000, 0.075)
    assert round(ds) == 528_606
    result = dscr(NOI, ds)
    assert result.ratio is not None and round(result.ratio, 2) == 1.31
    assert round(breakeven_ratio(256_000, ds, 1_000_000), 3) == 0.785
    ds85 = annual_debt_service(7_650_000, 0.075)
    assert round(ds85) == 641_879 and round(NOI / ds85, 2) == 1.08
    arm = annual_debt_service(7_650_000, 0.065)
    assert round(arm) == 580_238 and round(NOI / arm, 2) == 1.20


def test_ots_rate_reset_payment_ignores_the_two_years_paid() -> None:
    printed = annual_debt_service(7_650_000, 0.095)  # 30 years at 9.5% on the original principal
    assert round(printed) == 771_904 and round(NOI / printed, 2) == 0.90
    balance = remaining_balance(7_650_000, 0.065, 30, 24)
    recast = 12 * level_payment(balance, 0.095, 28)
    assert round(recast) == 763_960 and round(NOI / recast, 2) == 0.91


def test_ots_lower_noi_ratio_is_1_18_not_the_printed_1_19() -> None:
    ratio = dscr(0.9 * NOI, annual_debt_service(6_300_000, 0.075)).ratio
    assert ratio is not None and round(ratio, 2) == 1.18
    assert Fraction(624_600) / Fraction(528_606) < Fraction(1185, 1000)  # 1.18160..., below 1.185 at any rounding


def test_debt_yield_definition() -> None:
    assert debt_yield(NOI, 6_300_000) == pytest.approx(694_000 / 6_300_000, rel=1e-16)


def test_payment_and_balance_match_an_exact_schedule() -> None:
    rng = random.Random(2026)
    for _ in range(60):
        per_year = rng.choice([1, 2, 4, 12])
        years = rng.randint(1, 40)
        principal = round(rng.uniform(1e4, 5e7), 2)
        rate = rng.choice([0.0, round(rng.uniform(0.001, 0.15), 5)])
        exact_payment, balances = exact_schedule(principal, rate, years, per_year)
        payment = level_payment(principal, rate, years, payments_per_year=per_year)
        assert abs(Fraction(payment) - exact_payment) <= Fraction(1, 10**12) * exact_payment
        for k in sorted({0, 1, len(balances) // 2, len(balances) - 2, len(balances) - 1}):
            got = Fraction(remaining_balance(principal, rate, years, k, payments_per_year=per_year))
            assert abs(got - balances[k]) <= Fraction(1, 10**12) * Fraction(principal)


def test_llcr_of_cash_flows_equal_to_debt_service_is_one() -> None:
    # The present value at the loan's rate of the loan's own payments is the principal (annuity identity).
    for principal, rate, years, cover in [(1e7, 0.06, 15, 1.0), (2.5e8, 0.0825, 20, 1.35), (5e6, 0.0, 10, 1.2)]:
        payment = level_payment(principal, rate, years, payments_per_year=1)
        flows = [cover * payment] * years
        assert llcr(flows, rate, principal) == pytest.approx(cover, rel=1e-13)
        assert llcr(flows, rate, principal, debt_reserve=0.1 * principal) == pytest.approx(cover + 0.1, rel=1e-13)


def test_llcr_matches_the_definition_in_exact_arithmetic() -> None:
    rng = random.Random(7)
    worst = Fraction(0)
    for _ in range(200):
        flows = [rng.uniform(-1e6, 5e7) for _ in range(rng.randint(1, 30))]
        rate, debt, reserve = rng.uniform(0.0, 0.2), rng.uniform(1e6, 5e8), rng.choice([0.0, rng.uniform(0, 1e7)])
        exact = (sum(Fraction(cf) / (1 + Fraction(rate)) ** (t + 1) for t, cf in enumerate(flows))
                 + Fraction(reserve)) / Fraction(debt)
        scale = (sum(abs(Fraction(cf)) / (1 + Fraction(rate)) ** (t + 1) for t, cf in enumerate(flows))
                 + Fraction(reserve)) / Fraction(debt)
        worst = max(worst, abs(Fraction(llcr(flows, rate, debt, debt_reserve=reserve)) - exact) / scale)
    assert worst < Fraction(1, 10**14)


def boundary_case() -> tuple[float, float, float]:
    """(cash flow, debt service, minimum) with cash flow = minimum x debt service exactly in decimals, while the
    float ratio cash flow / debt service falls below the minimum."""
    for minimum in (1.1, 1.2, 1.25, 1.3, 1.35):
        for cents in range(1, 100_000):
            ds = cents / 100
            cf = float(Decimal(repr(minimum)) * Decimal(repr(ds)))
            exact_equal = Fraction(Decimal(repr(cf))) == Fraction(Decimal(repr(minimum))) * Fraction(Decimal(repr(ds)))
            if exact_equal and cf / ds < minimum:
                return cf, ds, minimum
    raise AssertionError("no boundary case found")


def test_minimum_is_compared_exactly() -> None:
    cf, ds, minimum = boundary_case()
    result = dscr(cf, ds, minimum=minimum)
    assert result.ratio is not None and result.ratio < minimum  # float says breach
    assert result.meets_minimum is True  # cash flow = minimum x debt service exactly
    assert dscr(cf - 0.01, ds, minimum=minimum).meets_minimum is False


def test_no_debt_service_and_negative_cash_flow() -> None:
    none = dscr(100.0, 0.0, minimum=1.2)
    assert none.ratio is None and none.meets_minimum is None and none.note
    negative = dscr(-50.0, 100.0, minimum=1.0)
    assert negative.ratio == -0.5 and negative.meets_minimum is False


@pytest.mark.parametrize(
    ("call", "match"),
    [
        (lambda: level_payment(0.0, 0.05, 10), "principal"),
        (lambda: level_payment(1e6, float("nan"), 10), "annual_rate"),
        (lambda: level_payment(1e6, 0.05, 10.5, payments_per_year=1), "whole number"),
        (lambda: level_payment(1e6, 0.05, 10, payments_per_year=0), "payments_per_year"),
        (lambda: level_payment(1e6, -12.0, 10), "exceed -1"),
        (lambda: remaining_balance(1e6, 0.05, 10, 121), "payments_made"),
        (lambda: dscr(100.0, -1.0), "negative"),
        (lambda: dscr(float("inf"), 1.0), "finite"),
        (lambda: dscr(100.0, 1.0, minimum=0.0), "minimum"),
        (lambda: debt_yield(1.0, 0.0), "loan_amount"),
        (lambda: breakeven_ratio(-1.0, 1.0, 1.0), "negative"),
        (lambda: llcr([], 0.05, 1.0), "at least one"),
        (lambda: llcr([1.0], -1.0, 1.0), "greater than -1"),
        (lambda: llcr([1.0], 0.05, 1.0, debt_reserve=-1.0), "debt_reserve"),
    ],
)
def test_invalid_inputs(call: object, match: str) -> None:
    with pytest.raises(ValueError, match=match):
        call()  # type: ignore[operator]


if __name__ == "__main__":
    ds = annual_debt_service(6_300_000, 0.075)
    print(f"OTS 70% LTV: debt service {ds:,.4f} (printed 528,606); DSCR {NOI / ds:.4f} (printed 1.31)")
    print(f"  breakeven {breakeven_ratio(256_000, ds, 1_000_000):.4f} (printed 78.5%)")
    ds85 = annual_debt_service(7_650_000, 0.075)
    print(f"OTS 85% LTV: {ds85:,.4f} (printed 641,879); DSCR {NOI / ds85:.4f} (printed 1.08)")
    arm = annual_debt_service(7_650_000, 0.065)
    print(f"OTS 6.5% start: {arm:,.4f} (printed 580,238); DSCR {NOI / arm:.4f} (printed 1.20)")
    reset = annual_debt_service(7_650_000, 0.095)
    balance = remaining_balance(7_650_000, 0.065, 30, 24)
    recast = 12 * level_payment(balance, 0.095, 28)
    print(f"OTS 9.5% reset: 30 years on the original principal {reset:,.4f} (printed 771,904), DSCR {NOI / reset:.4f};"
          f" recast on the balance {balance:,.2f} over 28 years {recast:,.4f}, DSCR {NOI / recast:.4f}")
    print(f"OTS NOI -10%: DSCR {0.9 * NOI / ds:.4f} (printed 1.19)")
    rng = random.Random(2026)
    worst_payment = worst_balance = Fraction(0)
    for _ in range(60):
        per_year = rng.choice([1, 2, 4, 12])
        years = rng.randint(1, 40)
        principal = round(rng.uniform(1e4, 5e7), 2)
        rate = rng.choice([0.0, round(rng.uniform(0.001, 0.15), 5)])
        exact_payment, balances = exact_schedule(principal, rate, years, per_year)
        worst_payment = max(worst_payment, abs(Fraction(level_payment(principal, rate, years, payments_per_year=per_year))
                                               - exact_payment) / exact_payment)
        for k in range(len(balances)):
            got = Fraction(remaining_balance(principal, rate, years, k, payments_per_year=per_year))
            worst_balance = max(worst_balance, abs(got - balances[k]) / Fraction(principal))
    print(f"60 random loans: worst payment error {float(worst_payment):.2e} (relative); "
          f"worst balance error {float(worst_balance):.2e} of the principal, every payment")
    cf, ds_b, minimum = boundary_case()
    print(f"boundary: cash flow {cf!r} / debt service {ds_b!r} = {cf / ds_b!r} against minimum {minimum}")
