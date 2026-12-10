"""Reference tests for agents/forensics.py: Altman Z-score, and both scores in exact arithmetic.

Sources: Altman (1968), "Financial Ratios, Discriminant Analysis and the Prediction of Corporate
Bankruptcy", J. Finance 23(4): Z = 1.2 X1 + 1.4 X2 + 3.3 X3 + 0.6 X4 + 0.999 X5 (ratios as
decimals); zones: < 1.81 distress, 1.81-2.99 grey, > 2.99 safe. Beneish (1999), "The Detection of
Earnings Manipulation", Financial Analysts Journal 55(5): M = -4.84 + 0.920 DSRI + 0.528 GMI +
0.404 AQI + 0.892 SGI + 0.115 DEPI - 0.172 SGAI + 4.679 TATA - 0.327 LVGI, flag above -1.78.
Hand-computed Beneish cases: tests/test_beneish.py. `worst_errors` evaluates both formulas in exact
rational arithmetic on seeded random cases; `uv run python tests/reference/test_forensics_reference.py`
prints the worst errors quoted in docs/validation/forensics.md.
"""

import random
from fractions import Fraction

import pytest

from lilavati.agents.forensics import ForensicEngine

SEED, N_CASES = 20261210, 2000


def _z(**kw: float) -> tuple[float, str]:
    base = {"working_capital": 100.0, "total_assets": 1000.0, "retained_earnings": 200.0, "ebit": 100.0,
                "market_value_equity": 900.0, "total_liabilities": 600.0, "sales": 1200.0}
    base.update(kw)
    r = ForensicEngine.calculate_altman_z_score(**base)
    return r.z_score, r.distress_zone


def test_hand_computed_z() -> None:
    # X = (0.1, 0.2, 0.1, 1.5, 1.2) -> 0.12 + 0.28 + 0.33 + 0.90 + 1.1988 = 2.8288 (grey)
    z, zone = _z()
    assert z == pytest.approx(2.8288, abs=1e-12)
    assert zone == "Grey"


def test_zones() -> None:
    assert _z(market_value_equity=100.0)[1] == "Grey"  # Z = 2.0288
    assert _z(ebit=200.0, market_value_equity=1200.0)[1] == "Safe"


def test_distress_zone_value() -> None:
    # Market equity must be positive; a negligible value leaves X4 at 0 to within 1e-11.
    z, zone = _z(market_value_equity=1e-9, sales=500.0)
    # 0.12 + 0.28 + 0.33 + 0 + 0.4995 = 1.2295
    assert z == pytest.approx(1.2295, abs=1e-9) and zone == "Distress"


def test_z_exactly_at_distress_boundary_is_grey() -> None:
    # X = (-0.099, 0.2, 0.1, 0.2, 1.2): -0.1188 + 0.28 + 0.33 + 0.12 + 1.1988 = 1.81 exactly, the
    # lower edge of Altman's grey zone. The float sum is 1.8099999999999998, which the old `<`
    # comparison classed "Distress".
    z, zone = _z(working_capital=-99.0, market_value_equity=120.0)
    assert z == pytest.approx(1.81, rel=1e-15)
    assert zone == "Grey"


def test_z_exactly_at_safe_boundary_is_grey() -> None:
    # 2.8288 - 0.9 + 0.6 * 1061.2 / 600 = 1.9288 + 1.0612 = 2.99, the upper edge of the grey zone.
    z, zone = _z(market_value_equity=1061.2)
    assert z == pytest.approx(2.99, rel=1e-15)
    assert zone == "Grey"


def test_z_just_outside_the_grey_zone() -> None:
    assert _z(working_capital=-100.0, market_value_equity=120.0)[1] == "Distress"  # Z = 1.8088
    assert _z(market_value_equity=1062.2)[1] == "Safe"  # Z = 2.991


@pytest.mark.parametrize("field", ["total_assets", "total_liabilities"])
def test_zero_denominator_raises_value_error_naming_the_input(field: str) -> None:
    # A zero denominator used to surface as a bare ZeroDivisionError with no hint which input was bad.
    with pytest.raises(ValueError, match=field):
        _z(**{field: 0.0})


@pytest.mark.parametrize("field", ["working_capital", "total_assets", "retained_earnings", "ebit",
                                   "market_value_equity", "total_liabilities", "sales"])
@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_input_raises_value_error_naming_the_input(field: str, bad: float) -> None:
    # A NaN used to give a NaN score classed "Safe": every zone comparison with NaN is false.
    with pytest.raises(ValueError, match=field):
        _z(**{field: bad})


@pytest.mark.parametrize("field", ["total_assets", "total_liabilities", "sales", "market_value_equity"])
def test_negative_input_raises_value_error_naming_the_input(field: str) -> None:
    with pytest.raises(ValueError, match=field):
        _z(**{field: -1.0})


def test_zero_sales_and_zero_market_equity_are_rejected() -> None:
    with pytest.raises(ValueError, match="sales"):
        _z(sales=0.0)
    with pytest.raises(ValueError, match="market_value_equity"):
        _z(market_value_equity=0.0)


@pytest.mark.parametrize("field", ["working_capital", "retained_earnings", "ebit"])
def test_negative_working_capital_retained_earnings_and_ebit_are_allowed(field: str) -> None:
    z, zone = _z(**{field: -100.0})
    assert z < 2.8288 and zone in {"Distress", "Grey", "Safe"}


# --- Float results against the published formulas in exact rational arithmetic ---
# fractions.Fraction on the exact binary value of every float input, so the measured error is the
# engine's rounding error alone. Coefficients as printed in the papers (decimal strings).

BENEISH = {"dsri": "0.920", "gmi": "0.528", "aqi": "0.404", "sgi": "0.892", "depi": "0.115",
           "sgai": "-0.172", "tata": "4.679", "lvgi": "-0.327"}
ALTMAN = {"x1": "1.2", "x2": "1.4", "x3": "3.3", "x4": "0.6", "x5": "0.999"}


def _beneish_indices(a: dict[str, float]) -> dict[str, Fraction]:
    q = {k: Fraction(v) for k, v in a.items()}

    def depreciation_rate(y: str) -> Fraction:
        return q[f"depreciation_{y}"] / (q[f"ppe_{y}"] + q[f"depreciation_{y}"])

    def leverage(y: str) -> Fraction:
        return (q[f"long_term_debt_{y}"] + q[f"current_liabilities_{y}"]) / q[f"total_assets_{y}"]

    def soft_assets(y: str) -> Fraction:
        return 1 - (q[f"current_assets_{y}"] + q[f"ppe_{y}"]) / q[f"total_assets_{y}"]

    def ratio(key: str, by: str, y: str) -> Fraction:
        return q[f"{key}_{y}"] / q[f"{by}_{y}"]

    gross_margin = {y: 1 - ratio("cogs", "revenue", y) for y in ("t", "t_minus_1")}
    return {
        "dsri": ratio("receivables", "revenue", "t") / ratio("receivables", "revenue", "t_minus_1"),
        "gmi": gross_margin["t_minus_1"] / gross_margin["t"],
        "aqi": soft_assets("t") / soft_assets("t_minus_1"),
        "sgi": q["revenue_t"] / q["revenue_t_minus_1"],
        "depi": depreciation_rate("t_minus_1") / depreciation_rate("t"),
        "sgai": ratio("sga", "revenue", "t") / ratio("sga", "revenue", "t_minus_1"),
        "lvgi": leverage("t") / leverage("t_minus_1"),
        "tata": (q["net_income_t"] - q["cfo_t"]) / q["total_assets_t"],
    }


def worst_errors(n_cases: int = N_CASES, seed: int = SEED) -> dict[str, float]:
    """Worst errors over seeded random firms, and the number of verdicts that differ from exact."""
    rng = random.Random(seed)
    worst: dict[str, float] = {"verdict mismatches": 0.0}

    def update(key: str, value: float) -> None:
        worst[key] = max(worst.get(key, 0.0), value)

    for _ in range(n_cases):  # Beneish: amounts as shares of revenue or total assets
        rev = {"t": rng.uniform(100.0, 1e5), "t_minus_1": rng.uniform(100.0, 1e5)}
        ta = {"t": rng.uniform(100.0, 1e5), "t_minus_1": rng.uniform(100.0, 1e5)}
        a: dict[str, float] = {}
        for y in ("t", "t_minus_1"):
            a |= {f"revenue_{y}": rev[y], f"cogs_{y}": rev[y] * rng.uniform(0.2, 0.9),
                  f"receivables_{y}": rev[y] * rng.uniform(0.01, 0.4), f"sga_{y}": rev[y] * rng.uniform(0.05, 0.3),
                  f"total_assets_{y}": ta[y], f"current_assets_{y}": ta[y] * rng.uniform(0.1, 0.5),
                  f"ppe_{y}": ta[y] * rng.uniform(0.05, 0.4), f"depreciation_{y}": ta[y] * rng.uniform(0.005, 0.05),
                  f"long_term_debt_{y}": ta[y] * rng.uniform(0.0, 0.4),
                  f"current_liabilities_{y}": ta[y] * rng.uniform(0.05, 0.3)}
        a |= {"net_income_t": rev["t"] * rng.uniform(-0.1, 0.2), "cfo_t": rev["t"] * rng.uniform(-0.1, 0.25)}
        res = ForensicEngine.calculate_beneish_m_score(**a)
        idx = _beneish_indices(a)
        terms = [Fraction(BENEISH[k]) * v for k, v in idx.items()]
        m = Fraction("-4.84") + sum(terms)
        for k, v in idx.items():
            update("Beneish indices, worst of 8 (rel)", float(abs(Fraction(getattr(res, k)) - v) / abs(v)))
        # the indices reach a few hundred (AQI when 1 - (CA + PPE)/TA is small): scale by the terms' size
        update("Beneish m_score (abs / (4.84 + sum |coefficient x index|))",
               float(abs(Fraction(res.m_score) - m) / (Fraction("4.84") + sum(abs(t) for t in terms))))
        update("Beneish m_score (abs)", float(abs(Fraction(res.m_score) - m)))
        worst["verdict mismatches"] += float(res.is_likely_manipulator != (m > Fraction("-1.78")))

    for _ in range(n_cases):  # Altman: ratios over the ranges a listed firm can show
        total_assets = rng.uniform(100.0, 1e6)
        z_in = {"working_capital": total_assets * rng.uniform(-0.3, 0.5), "total_assets": total_assets,
                "retained_earnings": total_assets * rng.uniform(-0.5, 0.6),
                "ebit": total_assets * rng.uniform(-0.2, 0.3),
                "market_value_equity": total_assets * rng.uniform(0.01, 3.0),
                "total_liabilities": total_assets * rng.uniform(0.1, 1.2), "sales": total_assets * rng.uniform(0.1, 3.0)}
        r = ForensicEngine.calculate_altman_z_score(**z_in)
        q = {k: Fraction(v) for k, v in z_in.items()}
        x = {"x1": q["working_capital"] / q["total_assets"], "x2": q["retained_earnings"] / q["total_assets"],
             "x3": q["ebit"] / q["total_assets"], "x4": q["market_value_equity"] / q["total_liabilities"],
             "x5": q["sales"] / q["total_assets"]}
        z = sum(Fraction(ALTMAN[k]) * v for k, v in x.items())
        update("Altman z_score (abs)", float(abs(Fraction(r.z_score) - z)))
        zone = "Distress" if z < Fraction("1.81") else ("Safe" if z > Fraction("2.99") else "Grey")
        worst["verdict mismatches"] += float(r.distress_zone != zone)
    return worst


BOUNDS = {  # about ten times the worst measured error (docs/validation/forensics.md)
    "Beneish indices, worst of 8 (rel)": 1e-14,
    "Beneish m_score (abs / (4.84 + sum |coefficient x index|))": 1e-14,
    "Altman z_score (abs)": 5e-14,
    "verdict mismatches": 0.0,
}


def test_float_results_match_the_published_formulas_in_exact_arithmetic() -> None:
    worst = worst_errors()
    for key, bound in BOUNDS.items():
        assert worst[key] <= bound, f"{key}: {worst[key]:.2g} > {bound:g}"


if __name__ == "__main__":
    print(f"seed {SEED}, {N_CASES} cases per score")
    for key, value in worst_errors().items():
        print(f"{key:62s} {value:.2g}")
