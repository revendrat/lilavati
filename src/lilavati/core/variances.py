"""Sales variances: price, volume, mix, quantity, market share and market size, summing exactly.

Conventions (read these before comparing with another system):

- Each product line gives budget and actual units sold, budget and actual selling prices, and a standard
  cost per unit. The standard margin per unit is budget price minus standard cost: pass the standard
  variable cost to value variances at standard contribution (as CPA Ireland's worked example does), the
  standard full cost for standard profit, or zero for standard revenue.
- Amounts are signed, positive favourable (more margin than budget) and negative adverse, in currency
  units. Inputs are read as exact decimals (a float as the shortest decimal that prints the same) and every
  variance is computed in exact rational arithmetic, then reported as the nearest float; the exact
  decomposition sums to the change in margin with no rounding residue.
- For product i with budget quantity BQ, actual quantity AQ, budget price BP, actual price AP and
  standard margin BM = BP - standard cost:
    price variance     = (AP - BP) x AQ
    volume variance    = (AQ - BQ) x BM
    mix variance       = (AQ - total AQ x BQ / total BQ) x BM   (actual total units in the budget mix)
    quantity variance  = (total AQ - total BQ) x WAM, with WAM = sum BQ x BM / total BQ, the budget
                         weighted average margin per unit
  so that volume = mix + quantity, and budget margin + price + volume = actual margin at standard cost
  (sum AQ x (AP - standard cost)).
- With the budgeted and actual market sizes (units), the quantity variance splits further, with budget share
  s = total BQ / budget market size:
    market share variance = (total AQ - s x actual market size) x WAM
    market size variance  = s x (actual market size - budget market size) x WAM
  so that quantity = market share + market size.
- Mix and quantity variances add units of different products, which is meaningful only when the units are
  comparable (watches of three kinds, not watches and straps); the caller decides.

Reference: Currie, J. (2024), "Advanced Sales and Marketing Variances", CPA Ireland, Professional Level
Performance Management, February 2024 (the Timekeeper Ltd. worked example). Checks: docs/validation/variances.md.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from fractions import Fraction

from pydantic import BaseModel, Field

from lilavati.core.journal import to_decimal


class ProductLine(BaseModel):
    name: str
    budget_units: float = Field(description="budgeted quantity sold, units, >= 0")
    actual_units: float = Field(description="actual quantity sold, units, >= 0")
    budget_price: float = Field(description="budgeted selling price per unit, currency")
    actual_price: float = Field(description="actual selling price per unit, currency")
    standard_cost: float = Field(description="standard cost per unit valued against (variable for contribution, "
                                             "full for profit, 0 for revenue), currency")


class LineVariances(BaseModel):
    name: str
    price: float
    volume: float
    mix: float
    budget_mix: float = Field(description="share of total budget units, decimal")
    actual_mix: float = Field(description="share of total actual units, decimal")


class SalesVariances(BaseModel):
    lines: list[LineVariances]
    budget_margin: float = Field(description="sum BQ x (BP - standard cost)")
    actual_margin: float = Field(description="sum AQ x (AP - standard cost): actual prices, standard costs")
    price: float
    volume: float
    mix: float
    quantity: float
    weighted_average_margin: float = Field(description="budget weighted average standard margin per unit")
    market_share: float | None = Field(default=None, description="None unless both market sizes are given")
    market_size: float | None = None
    budget_market_share: float | None = Field(default=None, description="total BQ / budget market size")


def _exact(value: float, what: str) -> Fraction:
    d: Decimal = to_decimal(value, what)
    return Fraction(d)


def sales_variances(
    lines: Sequence[ProductLine],
    *,
    budget_market_size: float | None = None,
    actual_market_size: float | None = None,
) -> SalesVariances:
    """Price, volume, mix and quantity variances, and market share and size when both sizes are given.

    See the module notes for the formulas and signs (positive favourable). Raises ``ValueError`` for no
    lines, repeated names, negative or non-finite quantities, non-finite prices or costs, zero total budget
    units, or only one market size, or a market size that is not positive.
    """
    if not lines:
        raise ValueError("at least one product line is needed.")
    names = [line.name for line in lines]
    if len(set(names)) != len(names):
        raise ValueError(f"product names must be unique, got {names}.")
    bq, aq, bp, ap, bm = [], [], [], [], []
    for line in lines:
        q_b = _exact(line.budget_units, f"{line.name}: budget_units")
        q_a = _exact(line.actual_units, f"{line.name}: actual_units")
        if q_b < 0 or q_a < 0:
            raise ValueError(f"{line.name}: units sold must not be negative.")
        p_b = _exact(line.budget_price, f"{line.name}: budget_price")
        p_a = _exact(line.actual_price, f"{line.name}: actual_price")
        cost = _exact(line.standard_cost, f"{line.name}: standard_cost")
        bq.append(q_b)
        aq.append(q_a)
        bp.append(p_b)
        ap.append(p_a)
        bm.append(p_b - cost)
    total_bq, total_aq = sum(bq, Fraction(0)), sum(aq, Fraction(0))
    if total_bq == 0:
        raise ValueError("total budget units are zero, so the budget mix is undefined.")
    wam = sum((q * m for q, m in zip(bq, bm, strict=True)), Fraction(0)) / total_bq

    rows = []
    price_total = volume_total = mix_total = Fraction(0)
    for line, q_b, q_a, p_b, p_a, m in zip(lines, bq, aq, bp, ap, bm, strict=True):
        price = (p_a - p_b) * q_a
        volume = (q_a - q_b) * m
        mix = (q_a - total_aq * q_b / total_bq) * m
        price_total += price
        volume_total += volume
        mix_total += mix
        rows.append(LineVariances(name=line.name, price=float(price), volume=float(volume), mix=float(mix),
                                  budget_mix=float(q_b / total_bq),
                                  actual_mix=float(q_a / total_aq) if total_aq else 0.0))
    quantity = (total_aq - total_bq) * wam
    budget_margin = sum((q * m for q, m in zip(bq, bm, strict=True)), Fraction(0))
    actual_margin = sum((q_a * (p_a - p_b + m) for q_a, p_a, p_b, m in zip(aq, ap, bp, bm, strict=True)),
                        Fraction(0))

    share = size = budget_share = None
    if (budget_market_size is None) != (actual_market_size is None):
        raise ValueError("give both budget_market_size and actual_market_size, or neither.")
    if budget_market_size is not None and actual_market_size is not None:
        m_b = _exact(budget_market_size, "budget_market_size")
        m_a = _exact(actual_market_size, "actual_market_size")
        if m_b <= 0 or m_a <= 0:
            raise ValueError("market sizes must be positive.")
        s = total_bq / m_b
        share, size, budget_share = (total_aq - s * m_a) * wam, s * (m_a - m_b) * wam, s

    return SalesVariances(
        lines=rows, budget_margin=float(budget_margin), actual_margin=float(actual_margin),
        price=float(price_total), volume=float(volume_total), mix=float(mix_total), quantity=float(quantity),
        weighted_average_margin=float(wam),
        market_share=None if share is None else float(share), market_size=None if size is None else float(size),
        budget_market_share=None if budget_share is None else float(budget_share),
    )
