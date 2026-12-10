# Validation: sustainability engine (`core/sustainability.py`)

Audited 2026-11-19; revised 2026-12-10 (threshold rounding, input validation, undefined ratios, a
comparison in exact arithmetic). Tests: `tests/reference/test_sustainability_reference.py`,
`tests/test_sustainability.py`, `tests/test_mcp_sustainability.py`.

The tolerances below are the worst errors measured on 10 December 2026 over the test cases. They are
not bounds derived for all inputs. Two kinds of reference are used:

- **Hand-computed cases** from the definitions (TCFD for WACI, ICMA for the coupon step-up, the
  model stated in the docstring for the carbon-price stress), with the arithmetic shown next to each
  expected value in the test.
- **Exact arithmetic.** The same definitions evaluated with Python's `fractions.Fraction` on the
  exact binary value of every input, written in the test independently of the engine's code, on
  2,000 seeded random cases per function (seed 20261210). The measured error is therefore the
  engine's floating-point rounding alone. `uv run python tests/reference/test_sustainability_reference.py`
  prints the figures quoted here; the test asserts bounds about ten times larger, and fails if a
  verdict differs from the exact one.

No published worked example with numbers was found for these three calculations, so the checks are
against the definitions, not against another implementation's output.

## `calculate_waci`

Conventions: WACI = Σ wᵢ · Eᵢ / Rᵢ with weights normalised to sum to one (long-only, non-negative);
Eᵢ in tCO2e (Scope 1 + 2), Rᵢ in millions of one currency, so WACI is in tCO2e per million of
revenue. `total_carbon_footprint` is Σ wᵢ · Eᵢ in tCO2e, which is not PCAF financed emissions.
`carbon_intensity_clean` is WACI ≤ threshold, with a relative tolerance of 1e-12.

| Check | Reference | Tolerance achieved | Status |
| :--- | :--- | :--- | :--- |
| Two holdings, weights 0.6 and 0.4: WACI = 0.6 · 50,000/500 + 0.4 · 120,000/800 = 120.0; unnormalised weights 6 and 4 give the same | TCFD (2017) WACI definition, hand-computed | 0 (exact) | pass |
| WACI and `total_carbon_footprint`, 2,000 random portfolios of 1 to 60 holdings | definition in exact arithmetic | WACI 9.8e-16 rel; footprint 5.9e-16 rel; 0 of 2,000 verdicts differ | pass |
| WACI exactly at the threshold: 0.1 · 1,990/10 + 0.9 · 890/10 = 100 | definition | float gives 100.00000000000001 (1.4e-14 abs) | **fixed**: the plain `<=` comparison classed it above a threshold of 100; now at the threshold within a relative 1e-12 |
| WACI of 100.01 against 100 | definition | n/a | pass (not clean) |
| Zero-sum or negative weights | definition (long-only) | `ValueError` | **fixed** (2026-11-19): zero-sum weights divided by zero; negative weights were accepted |
| NaN or infinite weight, emission or revenue; NaN, infinite or negative threshold | n/a | `ValueError` naming the input | **fixed**: a NaN emission gave WACI = NaN classed "not clean", and an infinite revenue gave an intensity of 0 |
| `total_carbon_footprint` meaning | PCAF Standard | n/a | **fixed (docs, 2026-11-19)**: was labelled "financed emissions"; it is Σ wᵢ·Eᵢ |

## `stress_test_carbon_tax`

Conventions: net cost = (Scope 1 + Scope 2) · price · (1 − pass-through), deducted from EBIT;
emissions times price must be in the money unit of revenue, EBIT and interest. "_pct" fields are
fractions (0.25 = 25%). `ebit_reduction_pct` = cost / |EBIT|, `None` when EBIT is zero.
`interest_coverage_after` = (EBIT − cost) / interest expense, `None` when interest expense is zero,
in which case no covenant is at risk. `is_covenant_at_risk` is coverage below the floor by more than
a relative 1e-12. Including Scope 2 is a modelling choice (pass Scope 2 = 0 for a Scope 1 tax).

| Check | Reference | Tolerance achieved | Status |
| :--- | :--- | :--- | :--- |
| (8,000 + 2,000) t · $100 · 0.5 = $500,000; EBIT 2.0M → 1.5M on revenue 10M; margins 20% → 15%; decline 25%; coverage 3.0, at risk under a 3.5 floor | model definition, hand-computed | 5.6e-17 rel (margins); 0 for the rest | pass |
| Full pass-through ⇒ no EBIT impact | limiting case | exact | pass |
| Net cost, margins, decline and coverage, 2,000 random firms (EBIT −20% to 50% of revenue, gross carbon cost 0 to 50% of revenue) | definition in exact arithmetic | net cost 2.3e-16 rel; margin before 1.0e-16 rel; decline 2.9e-16 rel; margin after and coverage 2.7e-16 of (abs(EBIT) + cost) scaled by revenue or interest; 0 of 2,000 verdicts differ | pass |
| Same cases, margin after and coverage relative to their own value | definition in exact arithmetic | 7.5e-14 rel, where EBIT − cost nearly cancels (the inputs' own conditioning, not the algorithm) | pass |
| EBIT decline computed as (EBIT − (EBIT − cost)) / abs(EBIT) | definition in exact arithmetic | before: 4.3e-13 rel; after (cost / abs(EBIT)): 2.9e-16 rel | **fixed**: cancellation when the cost is small next to EBIT |
| Coverage exactly at the floor: EBIT 0.3 / interest 0.1 = 3.0 against a 3.0 floor | definition | float gives 2.9999999999999996 (4.4e-16 abs) | **fixed**: reported a covenant at risk; now at the floor within a relative 1e-12 |
| Coverage 2.999 against 3.0 | definition | n/a | pass (at risk) |
| Zero EBIT | definition | `ebit_reduction_pct` = `None` | **fixed**: reported 0.0 ("no decline") while the cost took EBIT below zero |
| Zero interest expense | definition | `interest_coverage_after` = `None`, not at risk | **fixed**: the Python API returned infinity (the MCP tool sent null) |
| Negative EBIT | definition | decline relative to abs(EBIT) (EBIT −2.0 → −2.5 is 0.25) | pass |
| NaN or infinite input; negative interest, emissions, price or floor; revenue ≤ 0; pass-through outside [0, 1] | n/a | `ValueError` naming the input | **fixed**: a NaN revenue returned a result, a NaN floor meant no covenant was ever at risk, negative emissions gave a negative carbon cost and negative interest an infinite coverage |

## `evaluate_slb_covenant`

Conventions: the target is met when reported emissions ≤ baseline · (1 − target reduction), with a
relative tolerance of 1e-12; when missed, the coupon steps up by `step_up_bps` / 10,000 and the
annual penalty is notional · step-up. Every term of `SustainabilityLinkedBond` must be finite.

| Check | Reference | Tolerance achieved | Status |
| :--- | :--- | :--- | :--- |
| Missed target ⇒ coupon 4.00% → 4.25%, penalty = 50M · 25 bp = 125,000 | ICMA SLB Principles (2023), hand-computed | coupon 7.2e-17 rel; penalty exact | pass |
| Reduction, coupon and penalty, 2,000 random bonds (reported 0 to 150% of baseline) | definition in exact arithmetic | reduction 1.3e-16 abs; coupon 7.8e-18 abs; penalty 1.9e-16 rel; 0 of 2,000 verdicts differ | pass |
| Target met exactly (baseline 3.0, 10%, reported 2.7) | definition | n/a | **fixed** (2026-11-19): the ratio (0.09999999999999994) reported a miss |
| Non-positive baseline or notional | definition | `ValueError` | **fixed** (2026-11-19): baseline 0 divided by zero |
| NaN or infinite reported emissions; infinite or NaN bond terms | n/a | `ValueError` naming the input or field | **fixed**: NaN reported emissions triggered the step-up with a NaN reduction; infinite notional, coupon, baseline and step-up were accepted |

**Open.** No published worked example with numbers; the checks are against the definitions.
`total_carbon_footprint` is not PCAF financed emissions (it needs each holding's value and EVIC).
Removed an unimplemented "Climate VaR" claim from the module docstring (2026-11-19).
