"""Reference tests for core/daycount.py.

References: QuantLib 1.44 (test-only dependency): `Actual360`, `Actual365Fixed`, `ActualActual(ISDA)`,
`Thirty360(BondBasis | USA | European | ISDA)` and `InterestRate.compoundFactor / equivalentRate`; the
day-adjustment rules are those of QuantLib's `ql/time/daycounters/thirty360.cpp`. Compounding is also
checked against the same formulas evaluated with Python's `decimal` module at 60 significant digits on
the exact binary value of each input, independently of both implementations.
`uv run python tests/reference/test_daycount_reference.py` prints the worst errors quoted in
docs/validation/fixed_income.md.
"""

import calendar
import math
import random
from datetime import date, datetime
from decimal import Decimal, localcontext
from itertools import product

import pytest
import QuantLib as ql

from lilavati.core.daycount import (
    Compounding,
    DayCount,
    compound_factor,
    day_count,
    discount_factor,
    equivalent_rate,
    implied_rate,
    year_fraction,
)

SEED, N_RANDOM_PAIRS, N_RATE_CASES = 20261210, 20_000, 2_000
FREQUENCIES = (1, 2, 4, 12, 52, 365)
QL_COMPOUNDING = {Compounding.SIMPLE: ql.Simple, Compounding.COMPOUNDED: ql.Compounded,
                  Compounding.CONTINUOUS: ql.Continuous}


def _ql_date(d: date) -> ql.Date:
    return ql.Date(d.day, d.month, d.year)


def _ql_counter(convention: DayCount, termination: date | None = None) -> ql.DayCounter:
    return {
        DayCount.ACT_360: lambda: ql.Actual360(),
        DayCount.ACT_365_FIXED: lambda: ql.Actual365Fixed(),
        DayCount.ACT_ACT_ISDA: lambda: ql.ActualActual(ql.ActualActual.ISDA),
        DayCount.THIRTY_360_BOND_BASIS: lambda: ql.Thirty360(ql.Thirty360.BondBasis),
        DayCount.THIRTY_360_US: lambda: ql.Thirty360(ql.Thirty360.USA),
        DayCount.THIRTY_E_360: lambda: ql.Thirty360(ql.Thirty360.European),
        DayCount.THIRTY_E_360_ISDA: lambda: ql.Thirty360(ql.Thirty360.ISDA, _ql_date(termination or date(1901, 1, 1))),
    }[convention]()


def _special_dates() -> list[date]:
    """Month ends, the 28th to 31st, mid-month and first days, in common, leap and century years."""
    days: list[date] = []
    for year in (2023, 2024, 2025):
        for month in range(1, 13):
            last = calendar.monthrange(year, month)[1]
            days += [date(year, month, day) for day in (1, 15, 28, 29, 30, 31) if day <= last]
    days += [date(2000, 2, 28), date(2000, 2, 29), date(2000, 3, 1), date(2100, 2, 28), date(2100, 3, 1)]
    return days


def _random_date(rng: random.Random) -> date:
    if rng.random() < 0.5:  # month ends and the days around them, where the conventions differ
        year, month = rng.randint(1990, 2060), rng.randint(1, 12)
        last = calendar.monthrange(year, month)[1]
        return date(year, month, rng.choice([d for d in (28, 29, 30, 31) if d <= last] + [last]))
    return date.fromordinal(rng.randint(date(1990, 1, 1).toordinal(), date(2060, 12, 31).toordinal()))


def _date_pairs(seed: int = SEED, n_random: int = N_RANDOM_PAIRS) -> list[tuple[date, date]]:
    special = _special_dates()
    rng = random.Random(seed)
    return list(product(special, special)) + [(_random_date(rng), _random_date(rng)) for _ in range(n_random)]


def _decimal_log_factor(rate: float, t: float, comp: Compounding, f: int | None) -> Decimal:
    r, tt = Decimal(rate), Decimal(t)
    if comp is Compounding.SIMPLE:
        return (1 + r * tt).ln()
    if comp is Compounding.COMPOUNDED:
        assert f is not None
        return Decimal(f) * tt * (1 + r / Decimal(f)).ln()
    return r * tt


def _decimal_rate(log_factor: Decimal, t: float, comp: Compounding, f: int | None) -> Decimal:
    tt = Decimal(t)
    if comp is Compounding.SIMPLE:
        return (log_factor.exp() - 1) / tt
    if comp is Compounding.COMPOUNDED:
        assert f is not None
        return Decimal(f) * ((log_factor / (Decimal(f) * tt)).exp() - 1)
    return log_factor / tt


RATE_KINDS: list[tuple[Compounding, int | None]] = (
    [(Compounding.SIMPLE, None), (Compounding.CONTINUOUS, None)] + [(Compounding.COMPOUNDED, f) for f in FREQUENCIES]
)


def worst_errors(seed: int = SEED, n_random_pairs: int = N_RANDOM_PAIRS,
                 n_rate_cases: int = N_RATE_CASES) -> dict[str, float]:
    """Disagreements with QuantLib on day counts, and worst errors of the compounding functions."""
    worst: dict[str, float] = {"day counts differing from QuantLib": 0.0,
                               "year fractions differing from QuantLib (max abs)": 0.0}
    pairs = _date_pairs(seed, n_random_pairs)
    worst["date pairs"] = float(len(pairs))
    for convention in DayCount:
        fixed_counter = _ql_counter(convention, date(2199, 12, 31))
        for start, end in pairs:
            kw: dict[str, date] = {}
            counter = fixed_counter
            if convention is DayCount.THIRTY_E_360_ISDA:
                # the termination exception matters only when the end date is the termination date
                termination = end if start.day % 2 else date(2199, 12, 31)
                kw = {"termination_date": termination}
                counter = _ql_counter(convention, termination)
            n = day_count(start, end, convention, **kw)
            y = year_fraction(start, end, convention, **kw)
            worst["day counts differing from QuantLib"] += float(n != counter.dayCount(_ql_date(start), _ql_date(end)))
            diff = abs(y - counter.yearFraction(_ql_date(start), _ql_date(end)))
            worst["year fractions differing from QuantLib (max abs)"] = max(
                worst["year fractions differing from QuantLib (max abs)"], diff)

    rng = random.Random(seed)

    def update(key: str, value: float) -> None:
        worst[key] = max(worst.get(key, 0.0), value)

    with localcontext() as ctx:
        ctx.prec = 60
        for _ in range(n_rate_cases):
            rate, t = rng.uniform(-0.05, 0.30), rng.uniform(0.01, 50.0)
            for comp, f in RATE_KINDS:
                if comp is Compounding.SIMPLE and 1 + rate * t <= 0.1:
                    continue  # outside the simple rate's domain (1 + r t > 0), tested separately
                exact_log = _decimal_log_factor(rate, t, comp, f)
                exact_factor = exact_log.exp()
                ours = compound_factor(rate, t, comp, f)
                theirs = ql.InterestRate(rate, ql.Actual365Fixed(), QL_COMPOUNDING[comp], f or ql.Annual).compoundFactor(t)
                update("compound_factor (rel), ours", float(abs(Decimal(ours) - exact_factor) / exact_factor))
                update("compound_factor (rel), QuantLib", float(abs(Decimal(theirs) - exact_factor) / exact_factor))
                for to_comp, g in RATE_KINDS:
                    exact = _decimal_rate(exact_log, t, to_comp, g)
                    mine = equivalent_rate(rate, t, comp, to_comp, from_frequency=f, to_frequency=g)
                    ql_rate = ql.InterestRate(rate, ql.Actual365Fixed(), QL_COMPOUNDING[comp], f or ql.Annual)
                    ql_eq = ql_rate.equivalentRate(QL_COMPOUNDING[to_comp], g or ql.Annual, t).rate()
                    update("equivalent_rate (rel), ours", float(abs(Decimal(mine) - exact) / abs(exact)))
                    update("equivalent_rate (rel), QuantLib", float(abs(Decimal(ql_eq) - exact) / abs(exact)))
                    update("equivalent_rate ours vs QuantLib (rel)", float(abs(Decimal(mine) - Decimal(ql_eq)) / abs(exact)))
                    back = equivalent_rate(mine, t, to_comp, comp, from_frequency=g, to_frequency=f)
                    update("round trip (abs)", abs(back - rate))
    return worst


BOUNDS = {  # day counts must agree exactly; rate bounds about ten times the worst measured error
    "day counts differing from QuantLib": 0.0,
    "year fractions differing from QuantLib (max abs)": 0.0,
    "compound_factor (rel), ours": 3e-14,
    "equivalent_rate (rel), ours": 3e-14,
    # QuantLib's own error reaches 2e-10 (a 0.019% simple rate converted to daily compounding:
    # c^(1/(f t)) - 1 cancels); a wrong formula on either side would differ by far more
    "equivalent_rate ours vs QuantLib (rel)": 2e-9,
    "round trip (abs)": 2e-15,
}


def test_day_counts_and_compounding_match_the_references() -> None:
    # a quarter of the sample the script measures, to keep the suite fast; same seed
    worst = worst_errors(n_random_pairs=N_RANDOM_PAIRS // 4, n_rate_cases=N_RATE_CASES // 4)
    for key, bound in BOUNDS.items():
        assert worst[key] <= bound, f"{key}: {worst[key]:.2g} > {bound:g}"


# --- Hand-computed cases: each rule of QuantLib 1.44's thirty360.cpp, also asserted against QuantLib ---

@pytest.mark.parametrize(("start", "end", "convention", "expected"), [
    # Bond Basis: 31st start -> 30th; 31st end -> 30th only when the start is then the 30th
    (date(2024, 1, 31), date(2024, 3, 31), DayCount.THIRTY_360_BOND_BASIS, 60),   # 30*2 + (30 - 30)
    (date(2024, 1, 30), date(2024, 3, 31), DayCount.THIRTY_360_BOND_BASIS, 60),   # 30*2 + (30 - 30)
    (date(2024, 1, 29), date(2024, 3, 31), DayCount.THIRTY_360_BOND_BASIS, 62),   # 30*2 + (31 - 29)
    # 30E/360: every 31st -> 30th
    (date(2024, 1, 29), date(2024, 3, 31), DayCount.THIRTY_E_360, 61),            # 30*2 + (30 - 29)
    # 30/360 US: last of February -> 30th at the start; at the end only if the start was one too
    (date(2024, 2, 29), date(2024, 3, 31), DayCount.THIRTY_360_US, 30),           # 30*1 + (30 - 30)
    (date(2023, 2, 28), date(2024, 2, 29), DayCount.THIRTY_360_US, 360),          # 360 + (30 - 30)
    (date(2024, 1, 15), date(2024, 2, 29), DayCount.THIRTY_360_US, 44),           # 30*1 + (29 - 15)
    (date(2024, 1, 15), date(2024, 2, 29), DayCount.THIRTY_360_BOND_BASIS, 44),   # no February rule
    # actual days: 2024 is a leap year
    (date(2024, 1, 1), date(2025, 1, 1), DayCount.ACT_360, 366),
])
def test_hand_computed_day_counts(start: date, end: date, convention: DayCount, expected: int) -> None:
    assert day_count(start, end, convention) == expected
    assert _ql_counter(convention).dayCount(_ql_date(start), _ql_date(end)) == expected


def test_30e_360_isda_termination_date_exception() -> None:
    # Start on the last of February -> 30th. End on the last of February -> 30th unless it is the
    # termination date: 360 + (30 - 30) = 360 otherwise, 360 + (28 - 30) = 358 at the termination date.
    start, end = date(2024, 2, 29), date(2025, 2, 28)
    assert day_count(start, end, DayCount.THIRTY_E_360_ISDA, termination_date=date(2030, 2, 28)) == 360
    assert day_count(start, end, DayCount.THIRTY_E_360_ISDA, termination_date=end) == 358
    for termination, expected in ((date(2030, 2, 28), 360), (end, 358)):
        ql_count = _ql_counter(DayCount.THIRTY_E_360_ISDA, termination).dayCount(_ql_date(start), _ql_date(end))
        assert ql_count == expected


def test_act_act_isda_splits_by_calendar_year() -> None:
    # 2023-07-01 to 2024-07-01: 184 days of 365 in 2023, 182 days of 366 in 2024
    y = year_fraction(date(2023, 7, 1), date(2024, 7, 1), DayCount.ACT_ACT_ISDA)
    assert y == pytest.approx(184 / 365 + 182 / 366, abs=1e-15)
    assert year_fraction(date(2024, 7, 1), date(2023, 7, 1), DayCount.ACT_ACT_ISDA) == -y


def test_compounding_hand_computed() -> None:
    # 5% for 2 years: simple 1.1; annual 1.05^2 = 1.1025; semiannual 1.025^4 = 1.10381289...; continuous e^0.1
    assert compound_factor(0.05, 2.0, "simple") == pytest.approx(1.1, rel=1e-15)
    assert compound_factor(0.05, 2.0, "compounded", 1) == pytest.approx(1.1025, rel=1e-15)
    assert compound_factor(0.05, 2.0, "compounded", 2) == pytest.approx(1.025 ** 4, rel=1e-15)
    assert compound_factor(0.05, 2.0, "continuous") == pytest.approx(math.exp(0.1), rel=1e-15)
    assert discount_factor(0.05, 2.0, "compounded", 1) == pytest.approx(1 / 1.1025, rel=1e-15)
    # a 5% annual rate is 2 (sqrt(1.05) - 1) = 4.9390153...% semiannual and ln 1.05 continuous
    assert equivalent_rate(0.05, 1.0, "compounded", "compounded", from_frequency=1, to_frequency=2) == pytest.approx(
        2 * (math.sqrt(1.05) - 1), rel=1e-15)
    assert equivalent_rate(0.05, 3.0, "compounded", "continuous", from_frequency=1) == pytest.approx(
        math.log(1.05), rel=1e-15)
    assert implied_rate(1.1025, 2.0, "compounded", 1) == pytest.approx(0.05, rel=1e-14)


# --- Input validation ---

@pytest.mark.parametrize("bad", [datetime(2024, 1, 1, 12, 0), "2024-01-01", 20240101])
def test_dates_must_be_dates(bad: object) -> None:
    with pytest.raises(TypeError, match="start"):
        day_count(bad, date(2024, 6, 1), DayCount.ACT_360)  # type: ignore[arg-type]


def test_unknown_convention_is_rejected() -> None:
    with pytest.raises(ValueError):
        year_fraction(date(2024, 1, 1), date(2024, 6, 1), "ACT/365")


def test_termination_date_required_for_30e_360_isda_only() -> None:
    with pytest.raises(ValueError, match="termination_date"):
        day_count(date(2024, 1, 1), date(2024, 6, 1), DayCount.THIRTY_E_360_ISDA)
    with pytest.raises(ValueError, match="termination_date"):
        day_count(date(2024, 1, 1), date(2024, 6, 1), DayCount.THIRTY_E_360, termination_date=date(2030, 1, 1))


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
def test_non_finite_rate_or_time_is_rejected(bad: float) -> None:
    with pytest.raises(ValueError, match="rate"):
        compound_factor(bad, 1.0, "continuous")
    with pytest.raises(ValueError, match="t must"):
        equivalent_rate(0.05, bad, "continuous", "simple")


@pytest.mark.parametrize("frequency", [0, -2, 2.0, True, None])
def test_compounded_rates_need_a_positive_whole_frequency(frequency: object) -> None:
    with pytest.raises(ValueError, match="frequency"):
        compound_factor(0.05, 1.0, "compounded", frequency)  # type: ignore[arg-type]


def test_frequency_is_rejected_for_simple_and_continuous_rates() -> None:
    with pytest.raises(ValueError, match="frequency"):
        compound_factor(0.05, 1.0, "continuous", 2)
    with pytest.raises(ValueError, match="to_frequency"):
        equivalent_rate(0.05, 1.0, "continuous", "simple", to_frequency=4)


def test_time_and_factor_domains() -> None:
    with pytest.raises(ValueError, match="non-negative"):
        compound_factor(0.05, -1.0, "simple")
    with pytest.raises(ValueError, match="positive"):
        equivalent_rate(0.05, 0.0, "simple", "continuous")
    with pytest.raises(ValueError, match="1 \\+ rate / frequency"):
        compound_factor(-2.0, 1.0, "compounded", 2)
    with pytest.raises(ValueError, match="1 \\+ rate \\* t"):
        compound_factor(-0.5, 3.0, "simple")
    with pytest.raises(ValueError, match="factor must be positive"):
        implied_rate(0.0, 1.0, "continuous")


if __name__ == "__main__":
    print(f"seed {SEED}; rate cases {N_RATE_CASES} x {len(RATE_KINDS)} kinds x {len(RATE_KINDS)} targets")
    for key, value in worst_errors().items():
        print(f"{key:50s} {value:.2g}")
