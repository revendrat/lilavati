"""Sales variances against CPA Ireland's worked example and the definitions in exact arithmetic.

Reference: Currie, J. (2024), "Advanced Sales and Marketing Variances", CPA Ireland, Professional Level
Performance Management, February 2024 (read 2026-12-22 from cpaireland.ie, PDF text layer). Timekeeper Ltd.:

    product  budget price  budget variable cost  budget units  actual price  actual units
    A        100           60                    800           99            750
    B        75            45                    1,200         76            1,250
    C        50            30                    2,000         49            2,500

budget market 20,000 units, actual market 30,000 units. Printed (U adverse, F favourable): sales price
variances 750 U, 1,250 F, 2,500 U, total 2,000 U; sales volume 2,000 U, 1,500 F, 10,000 F, total 9,500 F;
sales mix 6,000 U, 3,000 U, 5,000 F, total 4,000 U; weighted average contribution 27; sales quantity 13,500 F;
market share 40,500 U; market size 54,000 F; "market share variance + market size variance = sales quantity
variance". The article's conclusion calls the market size variance "€10,000 favourable", which contradicts its
own 54,000 F (10,000 is the growth of the market in units); the test pins 54,000.

Without other published examples, the decomposition is checked against the definitions in exact rational
arithmetic on seeded random cases: price + volume = actual - budget margin, mix + quantity = volume and
share + size = quantity, with no residue. Run as a script to print the figures quoted in
docs/validation/variances.md.
"""

from __future__ import annotations

import random
from decimal import Decimal
from fractions import Fraction

import pytest

from lilavati.core.variances import ProductLine, sales_variances

TIMEKEEPER = [
    ProductLine(name="A", budget_units=800, actual_units=750, budget_price=100, actual_price=99, standard_cost=60),
    ProductLine(name="B", budget_units=1200, actual_units=1250, budget_price=75, actual_price=76, standard_cost=45),
    ProductLine(name="C", budget_units=2000, actual_units=2500, budget_price=50, actual_price=49, standard_cost=30),
]


def test_cpa_ireland_example_as_printed() -> None:
    r = sales_variances(TIMEKEEPER, budget_market_size=20_000, actual_market_size=30_000)
    assert [line.price for line in r.lines] == [-750, 1250, -2500] and r.price == -2000
    assert [line.volume for line in r.lines] == [-2000, 1500, 10000] and r.volume == 9500
    assert [line.mix for line in r.lines] == [-6000, -3000, 5000] and r.mix == -4000
    assert [line.budget_mix for line in r.lines] == [0.2, 0.3, 0.5]
    assert r.weighted_average_margin == 27 and r.quantity == 13500
    assert r.budget_market_share == 0.2
    assert r.market_share == -40500 and r.market_size == 54000  # not the conclusion's "10,000 favourable"
    assert r.actual_margin - r.budget_margin == r.price + r.volume == 7500


def test_revenue_basis_with_zero_cost() -> None:
    lines = [line.model_copy(update={"standard_cost": 0}) for line in TIMEKEEPER]
    r = sales_variances(lines)
    assert r.volume == (750 - 800) * 100 + (1250 - 1200) * 75 + (2500 - 2000) * 50
    assert r.market_share is None and r.market_size is None


def exact(x: float) -> Fraction:
    return Fraction(Decimal(repr(x)))


def random_case(rng: random.Random) -> tuple[list[ProductLine], float, float]:
    lines = []
    for k in range(rng.randint(1, 8)):
        price = round(rng.uniform(1, 500), 2)
        lines.append(ProductLine(
            name=f"P{k}", budget_units=rng.randint(0, 50_000), actual_units=rng.randint(0, 50_000),
            budget_price=price, actual_price=round(price * rng.uniform(0.8, 1.2), 2),
            standard_cost=round(price * rng.uniform(0.0, 1.1), 2)))
    if sum(line.budget_units for line in lines) == 0:
        lines[0] = lines[0].model_copy(update={"budget_units": 1})
    market_b = sum(line.budget_units for line in lines) * rng.uniform(1.5, 20)
    return lines, round(market_b, 3), round(market_b * rng.uniform(0.5, 1.5), 3)


def definitions(lines: list[ProductLine], m_b: float, m_a: float) -> dict[str, Fraction]:
    """The variances written out again from the definitions, exactly, independent of the engine's loop."""
    bq = {x.name: exact(x.budget_units) for x in lines}
    aq = {x.name: exact(x.actual_units) for x in lines}
    margin = {x.name: exact(x.budget_price) - exact(x.standard_cost) for x in lines}
    tb, ta = sum(bq.values()), sum(aq.values())
    wam = sum(bq[n] * margin[n] for n in bq) / tb
    share = tb / exact(m_b)
    return {
        "budget": sum(bq[n] * margin[n] for n in bq),
        "actual": sum(aq[x.name] * (exact(x.actual_price) - exact(x.standard_cost)) for x in lines),
        "price": sum((exact(x.actual_price) - exact(x.budget_price)) * aq[x.name] for x in lines),
        "volume": sum((aq[n] - bq[n]) * margin[n] for n in bq),
        "mix": sum((aq[n] - ta * bq[n] / tb) * margin[n] for n in bq),
        "quantity": (ta - tb) * wam,
        "market_share": (ta - share * exact(m_a)) * wam,
        "market_size": share * (exact(m_a) - exact(m_b)) * wam,
    }


def test_decomposition_sums_exactly_and_engine_matches_definitions() -> None:
    rng = random.Random(2026)
    for _ in range(300):
        lines, m_b, m_a = random_case(rng)
        d = definitions(lines, m_b, m_a)
        assert d["budget"] + d["price"] + d["volume"] == d["actual"]
        assert d["mix"] + d["quantity"] == d["volume"]
        assert d["market_share"] + d["market_size"] == d["quantity"]
        r = sales_variances(lines, budget_market_size=m_b, actual_market_size=m_a)
        got = {"budget": r.budget_margin, "actual": r.actual_margin, "price": r.price, "volume": r.volume,
               "mix": r.mix, "quantity": r.quantity, "market_share": r.market_share, "market_size": r.market_size}
        for key, value in got.items():
            assert value == float(d[key]), key  # the nearest float to the exact value


@pytest.mark.parametrize(
    ("lines", "kwargs", "match"),
    [
        ([], {}, "at least one"),
        ([TIMEKEEPER[0], TIMEKEEPER[0]], {}, "unique"),
        ([TIMEKEEPER[0].model_copy(update={"actual_units": -1})], {}, "negative"),
        ([TIMEKEEPER[0].model_copy(update={"budget_price": float("nan")})], {}, "finite"),
        ([TIMEKEEPER[0].model_copy(update={"budget_units": 0})], {}, "budget units are zero"),
        (TIMEKEEPER, {"budget_market_size": 20_000}, "both"),
        (TIMEKEEPER, {"budget_market_size": 0, "actual_market_size": 1}, "positive"),
    ],
)
def test_invalid_inputs(lines: list[ProductLine], kwargs: dict, match: str) -> None:
    with pytest.raises(ValueError, match=match):
        sales_variances(lines, **kwargs)


if __name__ == "__main__":
    r = sales_variances(TIMEKEEPER, budget_market_size=20_000, actual_market_size=30_000)
    print("Timekeeper Ltd. (positive favourable):")
    for line in r.lines:
        print(f"  {line.name}: price {line.price:,.0f}  volume {line.volume:,.0f}  mix {line.mix:,.0f}")
    print(f"  totals: price {r.price:,.0f}  volume {r.volume:,.0f}  mix {r.mix:,.0f}  quantity {r.quantity:,.0f}"
          f"  WAC {r.weighted_average_margin}  share {r.market_share:,.0f}  size {r.market_size:,.0f}")
    rng = random.Random(2026)
    cases = 0
    for _ in range(300):
        lines, m_b, m_a = random_case(rng)
        definitions(lines, m_b, m_a)
        cases += 1
    print(f"{cases} random cases: every decomposition sums exactly; every engine figure is the nearest float")
