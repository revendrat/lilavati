"""Merton credit spread against the model's own equations solved in 100-digit decimal arithmetic.

Reference: the two equations of Merton (1974) as in Hull (eqs. 24.3-24.4), E = V N(d1) - D e^{-rT} N(d2) and
sigma_E E = N(d1) sigma_V V, solved by Newton's method with `decimal`, and the spread from its definition,
-ln((V - E) / D) / T - r. The normal distribution is written out here (a series near zero, a continued fraction
in the tails), so nothing is shared with the engine. Newton starts at the engine's solution, which only picks
the root: the reference then has to satisfy both equations to 1e-80.

    uv run python tests/reference/test_merton_spread_reference.py     # the figures the validation page quotes
"""

from __future__ import annotations

import random
from decimal import Decimal as Dec
from decimal import getcontext, localcontext

import pytest

from lilavati.core.fixed_income import FixedIncomeEngine

DIGITS = 100
# pi to 100 decimals (OEIS A000796); checked below against Machin's formula
PI = Dec("3.1415926535897932384626433832795028841971693993751058209749445923078164062862089986280348253421170679")
Case = tuple[float, float, float, float, float]  # equity, equity volatility, debt, rate, years


def _pdf(x: Dec) -> Dec:
    return (-x * x / 2).exp() / (2 * PI).sqrt()


def _cdf(x: Dec) -> Dec:
    if abs(x) <= 6:  # Phi(x) = 1/2 + pdf(x) (x + x^3/3 + x^5/(3*5) + ...)
        term = total = x
        k = 1
        while abs(term) > Dec(10) ** -(DIGITS + 5):
            k += 2
            term *= x * x / k
            total += term
        return Dec("0.5") + _pdf(x) * total
    y = abs(x)  # upper tail: pdf(y) / (y + 1/(y + 2/(y + 3/(y + ...))))
    fraction = y
    for k in range(500, 0, -1):
        fraction = y + k / fraction
    tail = _pdf(y) / fraction
    return tail if x < 0 else 1 - tail


def reference_spread_bps(case: Case, start: tuple[float, float]) -> Dec:
    with localcontext() as ctx:
        ctx.prec = DIGITS
        e, sig_e, d, r, t = (Dec(v) for v in case)  # the exact binary value of each input
        root_t, pv = t.sqrt(), d * (-r * t).exp()
        v, s = Dec(start[0]), Dec(start[1])
        for _ in range(60):
            d1 = ((v / d).ln() + (r + s * s / 2) * t) / (s * root_t)
            d2 = d1 - s * root_t
            n1, p1 = _cdf(d1), _pdf(d1)
            f1 = v * n1 - pv * _cdf(d2) - e
            f2 = n1 * s * v - sig_e * e
            if abs(f1) < Dec("1e-80") * e and abs(f2) < Dec("1e-80") * e * sig_e:
                return max(Dec(0), (-((v - e) / d).ln() / t - r) * 10000)
            a, b = n1, v * p1 * root_t
            c, g = n1 * s + p1 / root_t, n1 * v - p1 * v * d2
            det = a * g - b * c
            v, s = v - (f1 * g - b * f2) / det, s - (a * f2 - c * f1) / det
        raise AssertionError(f"the reference did not converge for {case}")


def errors(case: Case) -> tuple[float, float, float]:
    """(engine spread, absolute error in bps, relative error or 0 for a spread below 1e-6 bps)."""
    got = FixedIncomeEngine.solve_merton_model(*case)
    want = reference_spread_bps(case, (got.asset_value, got.asset_volatility))
    gap = abs(Dec(got.theoretical_credit_spread_bps) - want)
    return got.theoretical_credit_spread_bps, float(gap), float(gap / want) if want > Dec("1e-6") else 0.0


def random_cases(n: int, seed: int = 20261230) -> list[Case]:
    rng = random.Random(seed)
    return [(10 ** rng.uniform(-1, 4), rng.uniform(0.05, 3.0), 10 ** rng.uniform(-1, 4), rng.uniform(-0.01, 0.12),
             10 ** rng.uniform(-0.7, 1.5)) for _ in range(n)]


# Almost certain default: V - E rounds to zero or below, and the engine once returned a spread of 0.
ROUNDED_AWAY: list[Case] = [
    (263.63114966195354, 2.9793257863966827, 2.359135866966081, 0.07067580728184014, 29.752188347153005),
    (1514.1557002553698, 2.8926727800746708, 582.4836111486616, 0.07160352927288968, 31.137837441590598),
    (6.543039688021421, 2.9952389373051354, 5979.6771254751175, 0.07161029258081325, 28.29333638521022),
]


def test_the_reference_normal_distribution() -> None:
    with localcontext() as ctx:
        ctx.prec = DIGITS

        def arctan_inverse(n: int) -> Dec:
            return sum((Dec((-1) ** k) / ((2 * k + 1) * Dec(n) ** (2 * k + 1)) for k in range(80)), Dec(0))

        assert abs(4 * (4 * arctan_inverse(5) - arctan_inverse(239)) - PI) < Dec("1e-95")  # Machin (1706)
        for x in (Dec("5.9"), Dec("6.1")):  # both branches: the derivative is the density, and the sides add to one
            h = Dec("1e-25")
            assert abs((_cdf(x + h) - _cdf(x - h)) / (2 * h) - _pdf(x)) < Dec("1e-45")
            assert abs(_cdf(x) + _cdf(-x) - 1) < Dec("1e-90")
    assert getcontext().prec != DIGITS


@pytest.mark.parametrize("case", ROUNDED_AWAY)
def test_spread_when_default_is_almost_certain(case: Case) -> None:
    spread, _, relative = errors(case)
    assert spread > 1000.0 and relative < 1e-11


def test_spread_on_random_firms() -> None:
    results = [errors(c) for c in random_cases(200)]
    assert max(absolute for _, absolute, _ in results) < 1e-7  # bps
    assert max(relative for _, _, relative in results) < 1e-7
    assert sum(s > 1000 for s, _, _ in results) >= 20 and sum(s < 1 for s, _, _ in results) >= 20


@pytest.mark.parametrize("debt", [1.0, 1e-6, 1e-12])
def test_small_debt_beside_large_equity(debt: float) -> None:
    """V - E loses the debt's digits when equity is much larger."""
    _, absolute, _ = errors((1e6, 0.9, debt, 0.04, 20.0))
    assert absolute < 1e-7


if __name__ == "__main__":
    out = [(*errors(c), c) for c in random_cases(1000) + ROUNDED_AWAY]
    print(f"{len(out)} cases; spread 0.0 returned: {sum(o[0] == 0 and o[1] > 1 for o in out)} with more than 1 bp due")
    print("worst absolute error (bps):", max(out, key=lambda o: o[1]))
    print("worst relative error:      ", max(out, key=lambda o: o[2]))
