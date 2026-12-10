"""Reference tests for core/sustainability.py.

Sources: TCFD (2017) "Implementing the Recommendations", Table 2 (WACI definition);
ICMA "Sustainability-Linked Bond Principles" (2023) for the step-up mechanism.
Expected values below are hand-computed from those definitions. `worst_errors` evaluates the
same definitions in exact rational arithmetic on seeded random cases;
`uv run python tests/reference/test_sustainability_reference.py` prints the worst errors quoted
in docs/validation/sustainability.md.
"""

import math
import random
from fractions import Fraction
from typing import Any

import pytest

from lilavati.core.sustainability import SustainabilityEngine
from lilavati.schemas.sustainability import SustainabilityLinkedBond

NAN, INF = math.nan, math.inf
SEED, N_CASES = 20261210, 2000


def _bond(target: float = 0.20, baseline: float = 100_000.0, **terms: float) -> SustainabilityLinkedBond:
    args: dict[str, Any] = {
        "isin": "XS0000000000", "notional": 50_000_000.0, "base_coupon_rate": 0.04,
        "target_reduction_pct": target, "baseline_emissions": baseline, "step_up_bps": 25.0,
        "target_year": 2026,
    }
    args.update(terms)
    return SustainabilityLinkedBond(**args)


def _stress(**over: float) -> Any:
    args = {"revenue": 10.0, "ebit": 2.0, "interest_expense": 0.5, "scope1_emissions": 1.0,
            "scope2_emissions": 0.0, "carbon_price_per_ton": 1.0, "pass_through_rate": 0.5,
            "covenant_interest_floor": 2.5}
    args.update(over)
    return SustainabilityEngine.stress_test_carbon_tax(**args)


def test_waci_hand_computed_tcfd() -> None:
    # 0.6 * 50000/500 + 0.4 * 120000/800 = 60 + 60 = 120 tCO2e / $M
    r = SustainabilityEngine.calculate_waci([0.6, 0.4], [50_000, 120_000], [500, 800])
    assert r.waci == pytest.approx(120.0, rel=1e-12)
    assert r.carbon_intensity_clean is False  # threshold 100


def test_waci_weights_are_normalised() -> None:
    a = SustainabilityEngine.calculate_waci([6, 4], [50_000, 120_000], [500, 800]).waci
    assert a == pytest.approx(120.0, rel=1e-12)


@pytest.mark.parametrize("weights", [[0.0, 0.0], [1.0, -0.5]])
def test_waci_rejects_invalid_weights(weights: list[float]) -> None:
    with pytest.raises(ValueError):
        SustainabilityEngine.calculate_waci(weights, [1.0, 1.0], [1.0, 1.0])


def test_carbon_tax_hand_computed() -> None:
    # (8000 + 2000) t * $100 * (1 - 0.5) = $500,000 absorbed; EBIT 2.0M -> 1.5M
    r = SustainabilityEngine.stress_test_carbon_tax(
        revenue=10_000_000, ebit=2_000_000, interest_expense=500_000,
        scope1_emissions=8_000, scope2_emissions=2_000, carbon_price_per_ton=100.0,
        pass_through_rate=0.5, covenant_interest_floor=3.5,
    )
    assert r.net_carbon_expense == pytest.approx(500_000)
    assert r.ebit_margin_before_pct == pytest.approx(0.20)
    assert r.ebit_margin_after_pct == pytest.approx(0.15)
    assert r.ebit_reduction_pct == pytest.approx(0.25)
    assert r.interest_coverage_after == pytest.approx(3.0)
    assert r.is_covenant_at_risk is True


def test_full_pass_through_has_no_ebit_impact() -> None:
    r = SustainabilityEngine.stress_test_carbon_tax(
        revenue=1e6, ebit=1e5, interest_expense=1e4, scope1_emissions=1e3,
        scope2_emissions=0.0, carbon_price_per_ton=200.0, pass_through_rate=1.0,
    )
    assert r.ebit_reduction_pct == 0.0


def test_slb_missed_target_steps_up_coupon() -> None:
    r = SustainabilityEngine.evaluate_slb_covenant(_bond(), reported_emissions=90_000)
    assert r.spt_achieved is False
    assert r.active_coupon_rate == pytest.approx(0.0425)
    assert r.annual_interest_penalty == pytest.approx(125_000.0)  # 50M * 25bp


def test_slb_target_met_exactly_is_not_missed_by_rounding() -> None:
    # 10% cut from 3.0 is exactly 2.7, but (3 - 2.7) / 3 evaluates to 0.09999999999999994 < 0.1
    # in floating point; the old ratio comparison wrongly reported a missed target.
    r = SustainabilityEngine.evaluate_slb_covenant(
        _bond(target=0.10, baseline=3.0), reported_emissions=2.7
    )
    assert r.spt_achieved is True
    assert r.active_coupon_rate == pytest.approx(0.04)


def test_slb_rejects_nonpositive_baseline() -> None:
    with pytest.raises(ValueError):
        _bond(baseline=0.0)


# --- Thresholds met exactly (decimal arithmetic) must not be missed through float rounding ---

def test_waci_exactly_at_threshold_is_clean() -> None:
    # 0.1 * 1990/10 + 0.9 * 890/10 = 19.9 + 80.1 = 100 exactly (TCFD definition, hand-computed).
    # The float sum is 100.00000000000001, which the old `<=` comparison put above the threshold.
    r = SustainabilityEngine.calculate_waci([0.1, 0.9], [1990.0, 890.0], [10.0, 10.0])
    assert r.waci == pytest.approx(100.0, rel=1e-15)
    assert r.carbon_intensity_clean is True


def test_waci_just_above_threshold_is_not_clean() -> None:
    # 0.1 * 1991/10 + 0.9 * 890/10 = 100.01
    r = SustainabilityEngine.calculate_waci([0.1, 0.9], [1991.0, 890.0], [10.0, 10.0])
    assert r.waci == pytest.approx(100.01, rel=1e-12)
    assert r.carbon_intensity_clean is False


def test_coverage_exactly_at_covenant_floor_is_not_at_risk() -> None:
    # EBIT 0.3 / interest 0.1 = 3.0 exactly; float division gives 2.9999999999999996, which the old
    # comparison put below a 3.0 floor and reported as a covenant at risk.
    r = _stress(revenue=1.0, ebit=0.3, interest_expense=0.1, scope1_emissions=0.0,
                carbon_price_per_ton=0.0, covenant_interest_floor=3.0)
    assert r.interest_coverage_after == pytest.approx(3.0, rel=1e-15)
    assert r.is_covenant_at_risk is False


def test_coverage_just_below_covenant_floor_is_at_risk() -> None:
    # 0.2999 / 0.1 = 2.999 < 3.0
    r = _stress(revenue=1.0, ebit=0.2999, interest_expense=0.1, scope1_emissions=0.0,
                carbon_price_per_ton=0.0, covenant_interest_floor=3.0)
    assert r.interest_coverage_after == pytest.approx(2.999, rel=1e-12)
    assert r.is_covenant_at_risk is True


# --- Undefined ratios are None, not a number that looks computed ---

def test_zero_ebit_has_no_reduction_fraction() -> None:
    # A decline relative to zero EBIT is undefined. The old code reported 0.0 ("no decline") although
    # the carbon cost of 1 * 1 * 0.5 = 0.5 took EBIT from 0 to -0.5.
    r = _stress(ebit=0.0)
    assert r.ebit_reduction_pct is None
    assert r.net_carbon_expense == pytest.approx(0.5)
    assert r.ebit_margin_after_pct == pytest.approx(-0.05)


def test_negative_ebit_reduction_is_relative_to_its_size() -> None:
    # EBIT -2.0 falls by 0.5 to -2.5: a decline of 0.5 / |-2.0| = 0.25.
    r = _stress(ebit=-2.0)
    assert r.ebit_reduction_pct == pytest.approx(0.25)


def test_zero_interest_expense_has_no_coverage_ratio() -> None:
    # EBIT / 0 has no value; the old code returned infinity, which JSON cannot carry (the MCP tool
    # sent null while the Python API returned inf). No interest means no coverage covenant to breach.
    r = _stress(interest_expense=0.0)
    assert r.interest_coverage_after is None
    assert r.is_covenant_at_risk is False


# --- Input validation: every input named in the error ---

@pytest.mark.parametrize("field", ["portfolio_weights", "emissions", "revenues_millions"])
@pytest.mark.parametrize("bad", [NAN, INF])
def test_waci_rejects_non_finite_inputs(field: str, bad: float) -> None:
    # A NaN emission gave WACI = NaN classed "not clean"; an infinite revenue gave an intensity of 0.
    args: dict[str, Any] = {"portfolio_weights": [0.5, 0.5], "emissions": [1.0, 1.0],
                            "revenues_millions": [1.0, 1.0]}
    args[field] = [bad, 1.0]
    with pytest.raises(ValueError, match=field):
        SustainabilityEngine.calculate_waci(**args)


@pytest.mark.parametrize("bad", [NAN, INF, -1.0])
def test_waci_rejects_invalid_threshold(bad: float) -> None:
    with pytest.raises(ValueError, match="paris_aligned_threshold"):
        SustainabilityEngine.calculate_waci([1.0], [1.0], [1.0], paris_aligned_threshold=bad)


STRESS_FIELDS = ["revenue", "ebit", "interest_expense", "scope1_emissions", "scope2_emissions",
                 "carbon_price_per_ton", "pass_through_rate", "covenant_interest_floor"]


@pytest.mark.parametrize("field", STRESS_FIELDS)
@pytest.mark.parametrize("bad", [NAN, INF, -INF])
def test_carbon_tax_rejects_non_finite_inputs(field: str, bad: float) -> None:
    # A NaN revenue used to return a result (NaN > 0 is false, so the positivity check passed), and a
    # NaN covenant floor made every comparison false, so no covenant was ever at risk.
    with pytest.raises(ValueError, match=field):
        _stress(**{field: bad})


@pytest.mark.parametrize("field", ["interest_expense", "scope1_emissions", "scope2_emissions",
                                   "carbon_price_per_ton", "covenant_interest_floor"])
def test_carbon_tax_rejects_negative_inputs(field: str) -> None:
    # Negative emissions gave a negative carbon cost (EBIT rose under a carbon tax); negative interest
    # expense gave an infinite coverage.
    with pytest.raises(ValueError, match=field):
        _stress(**{field: -1.0})


@pytest.mark.parametrize("bad", [NAN, INF])
def test_slb_rejects_non_finite_reported_emissions(bad: float) -> None:
    # NaN reported emissions used to trigger the step-up with a NaN realised reduction.
    with pytest.raises(ValueError, match="reported_emissions"):
        SustainabilityEngine.evaluate_slb_covenant(_bond(), reported_emissions=bad)


@pytest.mark.parametrize("field", ["notional", "base_coupon_rate", "baseline_emissions", "step_up_bps"])
@pytest.mark.parametrize("bad", [NAN, INF])
def test_slb_bond_rejects_non_finite_terms(field: str, bad: float) -> None:
    with pytest.raises(ValueError, match=field):
        _bond(**{field: bad})


# --- Float results against the definitions in exact rational arithmetic ---
# The reference evaluates each definition with fractions.Fraction on the exact binary value of every
# float input, so the measured error is the engine's rounding error alone. It is written from the
# definitions (TCFD, ICMA, the docstrings' model), not from the engine's code.

def _rel(x: float, ref: Fraction) -> float:
    return float(abs(Fraction(x) - ref) / abs(ref)) if ref != 0 else float(abs(Fraction(x)))


def worst_errors(n_cases: int = N_CASES, seed: int = SEED) -> dict[str, float]:
    """Worst error of each output over seeded random cases of realistic size, and verdict mismatches."""
    rng = random.Random(seed)
    worst: dict[str, float] = {"verdict mismatches": 0.0}

    def update(key: str, value: float) -> None:
        if key == "verdict mismatches":  # a count, not a maximum
            worst[key] += value
        else:
            worst[key] = max(worst.get(key, 0.0), value)

    for _ in range(n_cases):  # WACI: 1 to 60 holdings, unnormalised weights
        n = rng.randint(1, 60)
        w = [rng.uniform(0.001, 1.0) for _ in range(n)]
        e = [rng.uniform(0.0, 5e6) for _ in range(n)]
        r = [rng.uniform(1.0, 1e5) for _ in range(n)]
        threshold = rng.uniform(10.0, 5e5)
        res = SustainabilityEngine.calculate_waci(w, e, r, paris_aligned_threshold=threshold)
        total = sum(Fraction(x) for x in w)
        waci = sum(Fraction(wi) / total * Fraction(ei) / Fraction(ri) for wi, ei, ri in zip(w, e, r, strict=True))
        footprint = sum(Fraction(wi) / total * Fraction(ei) for wi, ei in zip(w, e, strict=True))
        update("waci (rel)", _rel(res.waci, waci))
        update("total_carbon_footprint (rel)", _rel(res.total_carbon_footprint, footprint))
        update("verdict mismatches", float(res.carbon_intensity_clean != (waci <= Fraction(threshold))))

    for _ in range(n_cases):  # carbon tax: gross liability 0 to 50% of revenue, EBIT -20% to 50%
        revenue = rng.uniform(1e3, 1e10)
        ebit = rng.uniform(-0.2, 0.5) * revenue
        interest = rng.uniform(1e-4, 0.2) * revenue
        price = rng.uniform(1.0, 300.0)
        emissions = rng.uniform(0.0, 0.5) * revenue / price
        scope1 = emissions * rng.uniform(0.0, 1.0)
        scope2 = emissions - scope1
        pass_through = rng.uniform(0.0, 1.0)
        floor = rng.uniform(0.5, 6.0)
        res = SustainabilityEngine.stress_test_carbon_tax(
            revenue, ebit, interest, scope1, scope2, price, pass_through, floor)
        q_ebit, q_rev, q_int = Fraction(ebit), Fraction(revenue), Fraction(interest)
        cost = (Fraction(scope1) + Fraction(scope2)) * Fraction(price) * (1 - Fraction(pass_through))
        after = q_ebit - cost
        # EBIT - cost can cancel; scale those errors by the operands' size (|EBIT| + cost)
        scale = abs(q_ebit) + cost
        assert res.ebit_reduction_pct is not None and res.interest_coverage_after is not None
        update("net_carbon_expense (rel)", _rel(res.net_carbon_expense, cost))
        update("ebit_margin_before_pct (rel)", _rel(res.ebit_margin_before_pct, q_ebit / q_rev))
        update("ebit_margin_after_pct (abs / ((|EBIT| + cost) / revenue))",
               float(abs(Fraction(res.ebit_margin_after_pct) - after / q_rev) / (scale / q_rev)))
        update("ebit_margin_after_pct (rel)", _rel(res.ebit_margin_after_pct, after / q_rev))
        update("ebit_reduction_pct (rel)", _rel(res.ebit_reduction_pct, cost / abs(q_ebit)))
        update("interest_coverage_after (abs / ((|EBIT| + cost) / interest))",
               float(abs(Fraction(res.interest_coverage_after) - after / q_int) / (scale / q_int)))
        update("interest_coverage_after (rel)", _rel(res.interest_coverage_after, after / q_int))
        update("verdict mismatches", float(res.is_covenant_at_risk != (after / q_int < Fraction(floor))))

    for _ in range(n_cases):  # SLB: reported emissions 0 to 150% of baseline
        baseline = rng.uniform(1.0, 1e7)
        bond = _bond(target=rng.uniform(0.0, 1.0), baseline=baseline, notional=rng.uniform(1e6, 1e9),
                     base_coupon_rate=rng.uniform(0.0, 0.1), step_up_bps=rng.uniform(0.0, 100.0))
        reported = rng.uniform(0.0, 1.5) * baseline
        res = SustainabilityEngine.evaluate_slb_covenant(bond, reported_emissions=reported)
        met = Fraction(reported) <= Fraction(baseline) * (1 - Fraction(bond.target_reduction_pct))
        step = Fraction(bond.step_up_bps) / 10000
        coupon = Fraction(bond.base_coupon_rate) + (0 if met else step)
        penalty = 0 if met else Fraction(bond.notional) * step
        reduction = (Fraction(baseline) - Fraction(reported)) / Fraction(baseline)
        update("realized_reduction_pct (abs)", float(abs(Fraction(res.realized_reduction_pct) - reduction)))
        update("active_coupon_rate (abs)", float(abs(Fraction(res.active_coupon_rate) - coupon)))
        update("annual_interest_penalty (rel)", _rel(res.annual_interest_penalty, Fraction(penalty)))
        update("verdict mismatches", float(res.spt_achieved != met))
    return worst


BOUNDS = {  # about ten times the worst measured error (docs/validation/sustainability.md)
    "waci (rel)": 1e-14,
    "total_carbon_footprint (rel)": 1e-14,
    "net_carbon_expense (rel)": 1e-14,
    "ebit_margin_before_pct (rel)": 1e-14,
    "ebit_margin_after_pct (abs / ((|EBIT| + cost) / revenue))": 1e-14,
    "ebit_reduction_pct (rel)": 1e-14,
    "interest_coverage_after (abs / ((|EBIT| + cost) / interest))": 1e-14,
    "realized_reduction_pct (abs)": 1e-14,
    "active_coupon_rate (abs)": 1e-15,
    "annual_interest_penalty (rel)": 1e-14,
    "verdict mismatches": 0.0,
}


def test_float_results_match_the_definitions_in_exact_arithmetic() -> None:
    worst = worst_errors()
    for key, bound in BOUNDS.items():
        assert worst[key] <= bound, f"{key}: {worst[key]:.2g} > {bound:g}"


if __name__ == "__main__":
    print(f"seed {SEED}, {N_CASES} cases per function")
    for key, value in worst_errors().items():
        print(f"{key:66s} {value:.2g}")
