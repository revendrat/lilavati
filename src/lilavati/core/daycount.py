"""Day-count fractions and conversions between compounding conventions.

Day counts follow the definitions in QuantLib 1.44 (``ql/time/daycounters/``), against which they are
tested date by date (`tests/reference/test_daycount_reference.py`). Rates are decimals (0.05 = 5%) and
times are year fractions, usually ``year_fraction`` under the instrument's day count. Nothing here
adjusts dates for holidays or business days, and ACT/ACT ICMA (which needs a coupon schedule) is not
implemented.
"""

from __future__ import annotations

import calendar
import math
from datetime import date, datetime
from enum import StrEnum


class DayCount(StrEnum):
    """Day-count conventions, named as in QuantLib 1.44.

    - ``ACT/360``: actual days / 360 (QuantLib ``Actual360``).
    - ``ACT/365F``: actual days / 365 (QuantLib ``Actual365Fixed``).
    - ``ACT/ACT ISDA``: each calendar year's days over that year's length (QuantLib
      ``ActualActual(ISDA)``).
    - ``30/360 Bond Basis``: a 31st start becomes the 30th; a 31st end becomes the 30th only if the
      start is then the 30th (QuantLib ``Thirty360(BondBasis)``, also "US (ISMA)"; not ISDA's 30E/360).
    - ``30/360 US``: as Bond Basis, and a start on the last day of February becomes the 30th, as does an
      end on the last day of February when the start was also one (QuantLib ``Thirty360(USA)``).
    - ``30E/360``: every 31st becomes the 30th (QuantLib ``Thirty360(European)``, Eurobond Basis).
    - ``30E/360 ISDA``: as 30E/360, and the last day of February becomes the 30th, except an end date
      equal to the termination date (QuantLib ``Thirty360(ISDA, terminationDate)``, "30/360 German").
    """

    ACT_360 = "ACT/360"
    ACT_365_FIXED = "ACT/365F"
    ACT_ACT_ISDA = "ACT/ACT ISDA"
    THIRTY_360_BOND_BASIS = "30/360 Bond Basis"
    THIRTY_360_US = "30/360 US"
    THIRTY_E_360 = "30E/360"
    THIRTY_E_360_ISDA = "30E/360 ISDA"


class Compounding(StrEnum):
    """How a rate accrues over a time t in years (QuantLib ``Simple``, ``Compounded``, ``Continuous``).

    Simple: 1 + r t. Compounded with frequency f per year: (1 + r/f)^(f t). Continuous: exp(r t).
    """

    SIMPLE = "simple"
    COMPOUNDED = "compounded"
    CONTINUOUS = "continuous"


_ACTUAL = (DayCount.ACT_360, DayCount.ACT_365_FIXED, DayCount.ACT_ACT_ISDA)


def _require_date(name: str, value: object) -> date:
    # datetime is a subclass of date; a time of day has no meaning in a day count
    if isinstance(value, datetime) or not isinstance(value, date):
        raise TypeError(f"{name} must be a datetime.date (not a datetime or a string), got {value!r}.")
    return value


def _is_last_of_february(d: date) -> bool:
    return d.month == 2 and d.day == calendar.monthrange(d.year, 2)[1]


def day_count(
    start: date, end: date, convention: DayCount | str, *, termination_date: date | None = None
) -> int:
    """Days from ``start`` to ``end`` under ``convention`` (negative when ``end`` precedes ``start``).

    Actual conventions count calendar days. 30/360 conventions adjust the day of month of each date as
    described in ``DayCount`` and return 360 (y2 - y1) + 30 (m2 - m1) + (d2 - d1), as QuantLib does.
    ``termination_date`` (the last date of the schedule, usually maturity) is required for 30E/360
    ISDA and rejected for every other convention.

    Raises ``TypeError`` for a date that is not a ``datetime.date`` and ``ValueError`` for an unknown
    convention or a misplaced or missing termination date.
    """
    convention = DayCount(convention)
    _require_date("start", start)
    _require_date("end", end)
    if convention is DayCount.THIRTY_E_360_ISDA:
        if termination_date is None:
            raise ValueError(
                "30E/360 ISDA needs termination_date: the last day of February is moved to the 30th "
                "except at the termination date."
            )
        _require_date("termination_date", termination_date)
    elif termination_date is not None:
        raise ValueError(f"termination_date applies only to 30E/360 ISDA, not to {convention.value}.")

    if convention in _ACTUAL:
        return (end - start).days

    d1, d2 = start.day, end.day
    # Each block reproduces QuantLib 1.44 thirty360.cpp; the order of the checks matters.
    if convention is DayCount.THIRTY_360_US:
        if _is_last_of_february(start):
            if _is_last_of_february(end):
                d2 = 30
            d1 = 30
        if d2 == 31 and d1 >= 30:
            d2 = 30
        if d1 == 31:
            d1 = 30
    elif convention is DayCount.THIRTY_360_BOND_BASIS:
        if d1 == 31:
            d1 = 30
        if d2 == 31 and d1 == 30:
            d2 = 30
    elif convention is DayCount.THIRTY_E_360:
        if d1 == 31:
            d1 = 30
        if d2 == 31:
            d2 = 30
    else:  # 30E/360 ISDA
        if d1 == 31:
            d1 = 30
        if d2 == 31:
            d2 = 30
        if _is_last_of_february(start):
            d1 = 30
        if end != termination_date and _is_last_of_february(end):
            d2 = 30
    return 360 * (end.year - start.year) + 30 * (end.month - start.month) + (d2 - d1)


def year_fraction(
    start: date, end: date, convention: DayCount | str, *, termination_date: date | None = None
) -> float:
    """Year fraction from ``start`` to ``end`` under ``convention`` (negative when ``end`` is earlier).

    ACT/360 and 30/360 conventions divide ``day_count`` by 360, ACT/365F by 365. ACT/ACT ISDA counts
    each whole calendar year in between as one and divides the days in the first and last calendar
    years by the length of those years (365 or 366); with ``end`` before ``start`` it is minus the
    fraction from ``end`` to ``start``, as in QuantLib. Arguments and errors as for ``day_count``.
    """
    convention = DayCount(convention)
    days = day_count(start, end, convention, termination_date=termination_date)
    if convention is DayCount.ACT_365_FIXED:
        return days / 365.0
    if convention is not DayCount.ACT_ACT_ISDA:
        return days / 360.0
    if start == end:
        return 0.0
    if start > end:
        return -year_fraction(end, start, convention)
    y1, y2 = start.year, end.year
    days_in_y1 = 366.0 if calendar.isleap(y1) else 365.0
    days_in_y2 = 366.0 if calendar.isleap(y2) else 365.0
    total = float(y2 - y1 - 1)
    total += (date(y1 + 1, 1, 1) - start).days / days_in_y1
    total += (end - date(y2, 1, 1)).days / days_in_y2
    return total


def _require_finite(name: str, value: float) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number, got {value!r}.")


def _require_frequency(compounding: Compounding, frequency: int | None, name: str) -> int:
    if compounding is not Compounding.COMPOUNDED:
        if frequency is not None:
            raise ValueError(f"{name} applies only to compounded rates, not to {compounding.value} ones.")
        return 0
    if isinstance(frequency, bool) or not isinstance(frequency, int) or frequency < 1:
        raise ValueError(
            f"{name} must be a positive whole number of periods per year for a compounded rate "
            f"(1 annual, 2 semiannual, 4 quarterly, 12 monthly), got {frequency!r}."
        )
    return frequency


def _log_compound_factor(rate: float, t: float, compounding: Compounding, frequency: int) -> float:
    if compounding is Compounding.SIMPLE:
        if 1.0 + rate * t <= 0.0:
            raise ValueError(f"1 + rate * t must be positive for a simple rate, got rate {rate}, t {t}.")
        return math.log1p(rate * t)
    if compounding is Compounding.COMPOUNDED:
        if 1.0 + rate / frequency <= 0.0:
            raise ValueError(
                f"1 + rate / frequency must be positive for a compounded rate, got rate {rate}, "
                f"frequency {frequency}."
            )
        return frequency * t * math.log1p(rate / frequency)
    return rate * t


def compound_factor(
    rate: float, t: float, compounding: Compounding | str, frequency: int | None = None
) -> float:
    """Growth of one unit at ``rate`` over ``t`` years: 1 + r t, (1 + r/f)^(f t) or exp(r t).

    ``rate`` is a decimal; ``t`` >= 0 in years; ``frequency`` (periods per year) is required for
    compounded rates and rejected for the others. The compounded factor is computed as
    exp(f t log1p(r/f)), which does not round 1 + r/f before raising it to a large power.

    Raises ``ValueError`` for a non-finite rate or time, a negative time, a missing or invalid
    frequency, or a factor that would not be positive (1 + r t <= 0, 1 + r/f <= 0).
    """
    compounding = Compounding(compounding)
    _require_finite("rate", rate)
    _require_finite("t", t)
    if t < 0:
        raise ValueError(f"t must be non-negative (years), got {t}.")
    f = _require_frequency(compounding, frequency, "frequency")
    if compounding is Compounding.SIMPLE:
        _log_compound_factor(rate, t, compounding, f)  # validates 1 + r t > 0
        return 1.0 + rate * t
    return math.exp(_log_compound_factor(rate, t, compounding, f))


def discount_factor(
    rate: float, t: float, compounding: Compounding | str, frequency: int | None = None
) -> float:
    """Present value of one unit due in ``t`` years: 1 / ``compound_factor``. Same arguments and errors."""
    return 1.0 / compound_factor(rate, t, compounding, frequency)


def implied_rate(
    factor: float, t: float, compounding: Compounding | str, frequency: int | None = None
) -> float:
    """The rate whose compound factor over ``t`` years is ``factor`` (QuantLib ``impliedRate``).

    Simple: (c - 1) / t; compounded: f (c^(1/(f t)) - 1), computed as f expm1(ln c / (f t));
    continuous: ln c / t. Raises ``ValueError`` unless ``factor`` > 0 and ``t`` > 0 are finite, and for
    a missing or invalid frequency.
    """
    compounding = Compounding(compounding)
    _require_finite("factor", factor)
    _require_finite("t", t)
    if factor <= 0:
        raise ValueError(f"factor must be positive, got {factor}.")
    if t <= 0:
        raise ValueError(f"t must be positive (years) to imply a rate, got {t}.")
    f = _require_frequency(compounding, frequency, "frequency")
    if compounding is Compounding.SIMPLE:
        return (factor - 1.0) / t
    return _rate_from_log_factor(math.log(factor), t, compounding, f)


def _rate_from_log_factor(log_factor: float, t: float, compounding: Compounding, frequency: int) -> float:
    if compounding is Compounding.SIMPLE:
        return math.expm1(log_factor) / t
    if compounding is Compounding.COMPOUNDED:
        return frequency * math.expm1(log_factor / (frequency * t))
    return log_factor / t


def equivalent_rate(
    rate: float,
    t: float,
    from_compounding: Compounding | str,
    to_compounding: Compounding | str,
    *,
    from_frequency: int | None = None,
    to_frequency: int | None = None,
) -> float:
    """The rate under ``to_compounding`` that grows one unit as much over ``t`` years as ``rate`` does.

    Equivalent to QuantLib's ``InterestRate.equivalentRate`` for simple, compounded and continuous
    rates. Computed through the log of the compound factor (log1p and expm1), so a conversion does not
    lose digits for small rates or long horizons. Conversions involving simple rates depend on ``t``;
    between compounded and continuous rates they do not. Raises ``ValueError`` unless ``t`` > 0, and
    as ``compound_factor`` for the rate and frequencies.
    """
    source = Compounding(from_compounding)
    target = Compounding(to_compounding)
    _require_finite("rate", rate)
    _require_finite("t", t)
    if t <= 0:
        raise ValueError(f"t must be positive (years) to convert a rate, got {t}.")
    f_from = _require_frequency(source, from_frequency, "from_frequency")
    f_to = _require_frequency(target, to_frequency, "to_frequency")
    return _rate_from_log_factor(_log_compound_factor(rate, t, source, f_from), t, target, f_to)
