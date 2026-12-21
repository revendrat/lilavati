"""Corporate finance: XNPV and XIRR of dated cash flows; loan payments and debt-service coverage.

Conventions (read these before comparing with another system):

- ``values[i]`` is a cash flow in currency units on ``dates[i]``, positive for money received, negative
  for money paid. The first date is the valuation date: every other date must be on or after it, as in
  Excel, which returns #NUM! when a date precedes the first. The other dates need not be sorted.
- Time is the year fraction from the first date, t_i = year_fraction(d_0, d_i), by default Actual/365
  Fixed (days / 365), the "365-day year" of Excel's XNPV and XIRR. Another day count can be named.
- ``rate`` is an annual effective rate, as a decimal (0.09 = 9%), compounded once a year:
  XNPV(r) = sum_i values[i] / (1 + r) ** t_i, defined for r > -1.
- XIRR is a rate r > -1 with XNPV(r) = 0. Written in x = 1 / (1 + r), XNPV is a sum of a_k x**t_k over the
  distinct times t_k (same-day flows netted), and Descartes' rule of signs, which holds for real exponents,
  bounds the number of positive roots x by the number of sign changes in a_k taken in date order. So with
  exactly one sign change there is exactly one XIRR (``unique=True``). With none there is no XIRR (raise).
  With more than one there may be several or none: the search scans a range of rates and raises, listing
  the rates found, if it finds more than one; a ``bracket`` selects one.
- The root is found by Brent's method on u = ln(1 + r) between two points where XNPV changes sign, and is
  checked: XNPV at the returned rate must be within 1e-9 of the sum of the absolute discounted flows, or
  the function raises. Excel iterates from a guess (default 10%) until the rate is accurate within
  0.000001 percent; it does not say which root it reports when there are several.

Debt service (lending conventions):

- ``level_payment``: the payment of a fully amortising loan with equal payments, made ``payments_per_year``
  times a year (12 by default) at the periodic rate ``annual_rate / payments_per_year`` (a nominal annual
  rate, as mortgage rates are quoted): A = P i / (1 - (1 + i) ** -n). Annual debt service is A times
  ``payments_per_year``. ``remaining_balance`` is the present value of the payments still due.
- ``dscr``: cash flow available for debt service over debt service in the same period (the OCC's
  Comptroller's Handbook, Commercial Real Estate Lending, 2022, p. 43: NOI over annual debt service). What
  counts as the cash flow (NOI, CFADS) is the caller's: covenant definitions differ from underwriting ones,
  as the handbook says. A minimum is compared exactly on the decimal inputs (cash flow >= minimum x debt
  service), so a ratio exactly at the minimum meets it. No debt service gives no ratio (``None``).
- ``debt_yield``: NOI over the loan amount (same handbook). ``breakeven_ratio``: operating expenses plus debt
  service over gross income before vacancy (OTS Examination Handbook 210, Appendix A, January 2009).
- ``llcr``: the loan life coverage ratio, (present value of the cash flow available for debt service over
  the remaining loan life + the debt reserve) / the outstanding loan (Saudi Central Bank, Guidelines on
  Management of Problem Loans, Appendix 2, 2020). Cash flows are for years t = 1..s, discounted at
  (1 + rate) ** -t. SAMA names both the weighted average cost of debt and the WACC as the discount rate, so
  the rate is a required input, not chosen here.

References: Microsoft, XNPV function and XIRR function (support.microsoft.com), whose worked examples are
reference tests; Office of Thrift Supervision (2009), Examination Handbook section 210, Appendix A, whose
worked example is a reference test; OCC (2022), Comptroller's Handbook: Commercial Real Estate Lending,
version 2.0; SAMA (2020), Guidelines on Management of Problem Loans, Appendix 2. Checks:
docs/validation/corporate_finance.md.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from fractions import Fraction

import numpy as np
from pydantic import BaseModel, Field
from scipy.optimize import brentq

from lilavati.core.daycount import DayCount, year_fraction

# Default XIRR search range for r: from -99.9999% to 1,000,000% a year, scanned on a uniform grid in ln(1 + r).
SEARCH_RANGE: tuple[float, float] = (-0.999999, 1e4)
_GRID_POINTS = 4001
_RESIDUAL_TOLERANCE = 1e-9


class XirrResult(BaseModel):
    rate: float = Field(description="annual effective internal rate of return, decimal (0.10 = 10%)")
    xnpv_at_rate: float = Field(description="XNPV at the returned rate, in currency units (the residual)")
    sign_changes: int = Field(description="sign changes of the date-ordered, same-day-netted cash flows")
    unique: bool = Field(description="True when the cash flows change sign once: no other rate > -1 exists")
    search_range: tuple[float, float] = Field(description="the rates searched (the bracket, if one was given)")
    note: str | None = Field(default=None, description="why the rate may not be the only one, when it may not")


def _times(values: Sequence[float], dates: Sequence[date], convention: DayCount | str) -> np.ndarray:
    if len(values) != len(dates):
        raise ValueError(f"values and dates must have the same length, got {len(values)} and {len(dates)}.")
    if len(values) < 2:
        raise ValueError("at least two cash flows are needed.")
    for i, v in enumerate(values):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            raise ValueError(f"values[{i}] must be a finite number, got {v!r}.")
    start = dates[0]
    t = []
    for i, d in enumerate(dates):
        ti = year_fraction(start, d, convention)  # validates the dates (datetime.date, not datetime)
        if ti < 0:
            raise ValueError(f"dates[{i}] = {d} is before the first date {start}; the first date is the "
                             "valuation date and no cash flow may precede it.")
        t.append(ti)
    return np.asarray(t, dtype=float)


def _require_rate(name: str, rate: float) -> None:
    if isinstance(rate, bool) or not isinstance(rate, (int, float)) or not math.isfinite(rate):
        raise ValueError(f"{name} must be a finite number, got {rate!r}.")
    if rate <= -1.0:
        raise ValueError(f"{name} must be greater than -1 (a rate of -100% or less has no discount factor), "
                         f"got {rate}.")


def xnpv(
    rate: float,
    values: Sequence[float],
    dates: Sequence[date],
    *,
    convention: DayCount | str = DayCount.ACT_365_FIXED,
) -> float:
    """Net present value at the first date: sum of ``values[i] / (1 + rate) ** t_i`` (see the module notes).

    ``rate`` is annual effective, decimal, > -1; t_i is the year fraction from ``dates[0]`` under
    ``convention`` (default Actual/365 Fixed, as Excel's XNPV). Raises ``ValueError`` for mismatched
    lengths, fewer than two flows, non-finite values, a date before the first, or a rate <= -1.
    """
    _require_rate("rate", rate)
    t = _times(values, dates, convention)
    log_discount = -t * math.log1p(rate)
    if np.max(log_discount) > 700.0:
        raise ValueError(f"discount factors overflow at rate {rate} over {float(np.max(t)):.4g} years.")
    return float(np.sum(np.asarray(values, dtype=float) * np.exp(log_discount)))


def count_sign_changes(values: Sequence[float], dates: Sequence[date],
                       convention: DayCount | str = DayCount.ACT_365_FIXED) -> int:
    """Sign changes in the cash flows taken in date order, with same-day flows netted and zeros dropped."""
    t = _times(values, dates, convention)
    netted: dict[float, float] = {}
    for ti, v in zip(t.tolist(), values, strict=True):
        netted[ti] = netted.get(ti, 0.0) + float(v)
    signs = [math.copysign(1.0, netted[ti]) for ti in sorted(netted) if netted[ti] != 0.0]
    return sum(1 for a, b in zip(signs, signs[1:], strict=False) if a != b)


def _scaled(u: float, p: np.ndarray, t: np.ndarray) -> tuple[float, float]:
    """XNPV at r = exp(u) - 1 times a positive factor exp(-m), and the same scale of the absolute terms.

    The factor keeps the exponentials finite for any u; it does not change the sign or the roots.
    """
    exponents = -t * u
    m = float(np.max(exponents))
    terms = p * np.exp(exponents - m)
    return float(np.sum(terms)), float(np.sum(np.abs(terms)))


def _solve(lo: float, hi: float, p: np.ndarray, t: np.ndarray) -> float:
    u = brentq(lambda x: _scaled(x, p, t)[0], lo, hi, xtol=1e-15, rtol=4 * np.finfo(float).eps, maxiter=200)
    value, scale = _scaled(u, p, t)
    if abs(value) > _RESIDUAL_TOLERANCE * scale:
        raise ValueError(f"the root finder stopped at r = {math.expm1(u)!r} with a relative XNPV residual of "
                         f"{abs(value) / scale:.3g}, above {_RESIDUAL_TOLERANCE}; no rate is returned.")
    return float(u)


def xirr(
    values: Sequence[float],
    dates: Sequence[date],
    *,
    bracket: tuple[float, float] | None = None,
    convention: DayCount | str = DayCount.ACT_365_FIXED,
) -> XirrResult:
    """Internal rate of return of dated cash flows: the annual effective r > -1 with XNPV(r) = 0.

    Without ``bracket``, rates in ``SEARCH_RANGE`` are scanned. With one sign change in the cash flows the
    rate is unique; with several the function raises if it finds more than one rate, naming them, and
    returns the one it finds otherwise with ``unique=False`` and a note. With ``bracket=(low, high)``
    the rate between them is returned; XNPV must have opposite signs at the two ends. Raises
    ``ValueError`` when the flows do not change sign (no rate exists), when no rate is found, or when the
    residual check fails. Inputs as for ``xnpv``.
    """
    t = _times(values, dates, convention)
    p = np.asarray(values, dtype=float)
    changes = count_sign_changes(values, dates, convention)
    if changes == 0:
        raise ValueError("the cash flows must include at least one payment and one receipt (they never change "
                         "sign), so no rate makes XNPV zero.")

    def result(u: float, search: tuple[float, float], note: str | None) -> XirrResult:
        rate = math.expm1(u)
        return XirrResult(rate=rate, xnpv_at_rate=xnpv(rate, values, dates, convention=convention),
                          sign_changes=changes, unique=changes == 1, search_range=search, note=note)

    if bracket is not None:
        low, high = bracket
        _require_rate("bracket low", low)
        _require_rate("bracket high", high)
        if not low < high:
            raise ValueError(f"bracket must be (low, high) with low < high, got {bracket}.")
        u_lo, u_hi = math.log1p(low), math.log1p(high)
        f_lo, f_hi = _scaled(u_lo, p, t)[0], _scaled(u_hi, p, t)[0]
        if f_lo == 0.0:
            return result(u_lo, bracket, None)
        if f_hi == 0.0:
            return result(u_hi, bracket, None)
        if (f_lo > 0) == (f_hi > 0):
            raise ValueError(f"XNPV has the same sign at both ends of the bracket {bracket}; there may be no "
                             "rate, or an even number of rates, between them.")
        note = None if changes == 1 else f"the cash flows change sign {changes} times; other rates may exist."
        return result(_solve(u_lo, u_hi, p, t), bracket, note)

    grid = np.linspace(math.log1p(SEARCH_RANGE[0]), math.log1p(SEARCH_RANGE[1]), _GRID_POINTS)
    f = np.array([_scaled(float(u), p, t)[0] for u in grid])
    roots: list[float] = []
    for i in range(len(grid) - 1):
        if f[i] == 0.0:
            roots.append(float(grid[i]))
        elif f[i + 1] != 0.0 and (f[i] > 0) != (f[i + 1] > 0):
            roots.append(_solve(float(grid[i]), float(grid[i + 1]), p, t))
    if f[-1] == 0.0:
        roots.append(float(grid[-1]))

    if not roots:
        where = ("the one rate lies outside it" if changes == 1
                 else "there may be no rate, or rates outside it or too close together to separate")
        raise ValueError(f"no rate in {SEARCH_RANGE} makes XNPV zero; {where}. Pass a bracket to search elsewhere.")
    if len(roots) > 1:
        found = ", ".join(f"{math.expm1(u):.10g}" for u in roots)
        raise ValueError(f"the cash flows change sign {changes} times and XNPV is zero at more than one rate "
                         f"({found}); the IRR is not unique. Pass a bracket to choose one, or use XNPV.")
    note = None if changes == 1 else (
        f"the cash flows change sign {changes} times; one rate was found in {SEARCH_RANGE}, but rates outside "
        "it, or two rates closer together than the scan's step, cannot be ruled out.")
    return result(roots[0], SEARCH_RANGE, note)


# --- Debt service -------------------------------------------------------------------------------------------

def _require_finite(name: str, value: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number, got {value!r}.")
    return float(value)


def _require_positive(name: str, value: float) -> float:
    if _require_finite(name, value) <= 0.0:
        raise ValueError(f"{name} must be positive, got {value}.")
    return float(value)


def _periods(years: float, payments_per_year: int) -> int:
    if isinstance(payments_per_year, bool) or not isinstance(payments_per_year, int) or payments_per_year < 1:
        raise ValueError(f"payments_per_year must be a positive integer, got {payments_per_year!r}.")
    n = _require_positive("years", years) * payments_per_year
    if abs(n - round(n)) > 1e-9:
        raise ValueError(f"years x payments_per_year must be a whole number of payments, got {n}.")
    return round(n)


def _annuity_factor(i: float, n: int) -> float:
    """(1 - (1 + i) ** -n) / i, the present value of n payments of 1; n for i = 0."""
    if i == 0.0:
        return float(n)
    return -math.expm1(-n * math.log1p(i)) / i


def level_payment(principal: float, annual_rate: float, years: float, *, payments_per_year: int = 12) -> float:
    """Payment per period of a fully amortising loan with equal payments (see the module notes).

    ``annual_rate`` is nominal, decimal, divided by ``payments_per_year`` for the periodic rate (0.075 =
    7.5% a year, 0.625% a month); ``years * payments_per_year`` must be a whole number of payments.
    """
    p = _require_positive("principal", principal)
    rate = _require_finite("annual_rate", annual_rate)
    n = _periods(years, payments_per_year)
    i = rate / payments_per_year
    if i <= -1.0:
        raise ValueError(f"the periodic rate annual_rate / payments_per_year must exceed -1, got {i}.")
    return p / _annuity_factor(i, n)


def remaining_balance(principal: float, annual_rate: float, years: float, payments_made: int, *,
                      payments_per_year: int = 12) -> float:
    """Balance outstanding after ``payments_made`` level payments: the present value of those still due."""
    payment = level_payment(principal, annual_rate, years, payments_per_year=payments_per_year)
    n = _periods(years, payments_per_year)
    if isinstance(payments_made, bool) or not isinstance(payments_made, int) or not 0 <= payments_made <= n:
        raise ValueError(f"payments_made must be an integer from 0 to {n}, got {payments_made!r}.")
    return payment * _annuity_factor(annual_rate / payments_per_year, n - payments_made)


def _exact(value: float) -> Fraction:
    """The decimal a float was typed as (0.1 is one tenth), as in the Z3 checks."""
    return Fraction(Decimal(repr(value)))


class CoverageResult(BaseModel):
    ratio: float | None = Field(description="cash flow / debt service; None when there is no debt service")
    cash_flow: float = Field(description="cash flow available for debt service, currency units")
    debt_service: float = Field(description="principal and interest due in the same period, currency units")
    minimum: float | None = Field(default=None, description="the required minimum ratio, if one was given")
    meets_minimum: bool | None = Field(default=None, description="cash flow >= minimum x debt service, exact")
    note: str | None = None


def dscr(cash_flow_available: float, debt_service: float, *, minimum: float | None = None) -> CoverageResult:
    """Debt service coverage ratio: cash flow available for debt service / debt service (module notes).

    Both in currency units over the same period. A negative cash flow gives a negative ratio. With no
    debt service (zero) the ratio is undefined: ``ratio=None`` and, with a minimum, ``meets_minimum=None``.
    Raises ``ValueError`` for non-finite inputs, negative debt service or a non-positive minimum.
    """
    cf = _require_finite("cash_flow_available", cash_flow_available)
    ds = _require_finite("debt_service", debt_service)
    if ds < 0.0:
        raise ValueError(f"debt_service must not be negative, got {ds}.")
    if minimum is not None:
        _require_positive("minimum", minimum)
    if ds == 0.0:
        return CoverageResult(ratio=None, cash_flow=cf, debt_service=ds, minimum=minimum,
                              note="no debt service in the period, so the ratio is undefined")
    meets = None if minimum is None else _exact(cf) >= _exact(minimum) * _exact(ds)
    return CoverageResult(ratio=cf / ds, cash_flow=cf, debt_service=ds, minimum=minimum, meets_minimum=meets)


def debt_yield(net_operating_income: float, loan_amount: float) -> float:
    """NOI / loan amount, as a decimal (0.09 = 9%), the OCC's debt yield."""
    return _require_finite("net_operating_income", net_operating_income) / _require_positive("loan_amount",
                                                                                                loan_amount)


def breakeven_ratio(operating_expenses: float, debt_service: float, gross_income: float) -> float:
    """(Operating expenses + debt service) / gross income before vacancy, as a decimal (OTS 2009)."""
    opex = _require_finite("operating_expenses", operating_expenses)
    ds = _require_finite("debt_service", debt_service)
    if opex < 0.0 or ds < 0.0:
        raise ValueError("operating_expenses and debt_service must not be negative.")
    return (opex + ds) / _require_positive("gross_income", gross_income)


def llcr(cash_flows_available: Sequence[float], discount_rate: float, outstanding_debt: float, *,
         debt_reserve: float = 0.0) -> float:
    """Loan life coverage ratio (SAMA 2020, module notes): (sum_t CF_t (1 + r) ** -t + reserve) / debt.

    ``cash_flows_available[t - 1]`` is the cash flow available for debt service in year t = 1..s of the
    remaining loan life; ``discount_rate`` is annual, decimal, > -1, and named by the caller.
    """
    if len(cash_flows_available) == 0:
        raise ValueError("cash_flows_available must cover at least one year of the loan life.")
    flows = [_require_finite(f"cash_flows_available[{k}]", v) for k, v in enumerate(cash_flows_available)]
    _require_rate("discount_rate", discount_rate)
    debt = _require_positive("outstanding_debt", outstanding_debt)
    reserve = _require_finite("debt_reserve", debt_reserve)
    if reserve < 0.0:
        raise ValueError(f"debt_reserve must not be negative, got {reserve}.")
    log_growth = math.log1p(discount_rate)
    present_value = math.fsum(cf * math.exp(-(t + 1) * log_growth) for t, cf in enumerate(flows))
    return (present_value + reserve) / debt

