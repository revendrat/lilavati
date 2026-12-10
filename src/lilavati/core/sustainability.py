"""
Sustainable Finance & Climate Risk Core Engine.

Implements rigorous quantitative modeling for:
1. Carbon Accounting & Weighted Average Carbon Intensity (WACI)
2. Climate Transition Stress Testing (Shadow Carbon Pricing on Operating Margins & Debt Covenants)
3. Sustainability-Linked Bond (SLB) Coupon Step-Up Covenant Evaluation
"""

from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from lilavati.schemas.sustainability import (
    CarbonTaxStressResult,
    SLBCovenantResult,
    SustainabilityLinkedBond,
)

# Relative tolerance for comparing a computed value with a threshold, so that a value equal to the
# threshold in decimal arithmetic is not pushed across it by float rounding (e.g. 0.3 / 0.1 is
# 2.9999999999999996). It is far below any economically meaningful difference.
THRESHOLD_REL_TOL = 1e-12


def _at_or_below(value: float, limit: float) -> bool:
    """True if ``value <= limit``, counting values within ``THRESHOLD_REL_TOL`` of the limit as equal."""
    return value <= limit or math.isclose(value, limit, rel_tol=THRESHOLD_REL_TOL)


def _require_finite(**values: float) -> None:
    for name, value in values.items():
        if not math.isfinite(value):
            raise ValueError(f"{name} must be a finite number, got {value}.")


def _require_non_negative(**values: float) -> None:
    for name, value in values.items():
        if value < 0:
            raise ValueError(f"{name} must be non-negative, got {value}.")


class PortfolioCarbonResult(BaseModel):
    """Portfolio-level carbon metrics according to TCFD and PCAF standards."""

    model_config = ConfigDict(frozen=True)

    waci: float = Field(..., description="Weighted Average Carbon Intensity (tCO2e / $M revenue)")
    total_carbon_footprint: float = Field(
        ...,
        description=(
            "Portfolio-weight-averaged absolute emissions sum(w_i * E_i) (tCO2e). This is NOT "
            "PCAF financed emissions, which need position value and EVIC per holding."
        ),
    )
    carbon_intensity_clean: bool = Field(
        ...,
        description=(
            "True if WACI is at or below the threshold (relative tolerance 1e-12, so a WACI equal "
            "to the threshold in decimal arithmetic counts as at it)"
        ),
    )


class SustainabilityEngine:
    """Deterministic analytics for climate finance and sustainability modeling."""

    @staticmethod
    def calculate_waci(
        portfolio_weights: Sequence[float],
        emissions: Sequence[float],
        revenues_millions: Sequence[float],
        paris_aligned_threshold: float = 100.0,
    ) -> PortfolioCarbonResult:
        """
        Computes the Weighted Average Carbon Intensity (WACI), TCFD (2017, 2021 annex):
        WACI = sum(w_i * (Emissions_i / Revenue_i_in_millions)), in tCO2e per $M revenue.

        Emissions should be Scope 1 + 2 (tCO2e) per TCFD. Weights must be non-negative
        (long-only); they are normalised to sum to 1. ``carbon_intensity_clean`` is WACI <=
        ``paris_aligned_threshold``, with a relative tolerance of 1e-12 so that a WACI equal to the
        threshold in decimal arithmetic is not pushed above it by float rounding.

        Raises ``ValueError`` naming the input for a NaN or infinite value, a negative threshold,
        mismatched lengths, a non-positive revenue, negative emissions or invalid weights.
        """
        w = np.asarray(portfolio_weights, dtype=np.float64)
        e = np.asarray(emissions, dtype=np.float64)
        r = np.asarray(revenues_millions, dtype=np.float64)

        if not (len(w) == len(e) == len(r)):
            raise ValueError(
                f"Dimension mismatch: weights ({len(w)}), emissions ({len(e)}), revenues ({len(r)})"
            )
        for name, arr in (("portfolio_weights", w), ("emissions", e), ("revenues_millions", r)):
            if not np.all(np.isfinite(arr)):
                raise ValueError(f"{name} must contain only finite numbers (no NaN or infinity).")
        _require_finite(paris_aligned_threshold=paris_aligned_threshold)
        _require_non_negative(paris_aligned_threshold=paris_aligned_threshold)
        if np.any(r <= 0):
            raise ValueError("Revenues must be strictly positive to compute carbon intensity.")

        if np.any(w < 0) or np.sum(w) <= 0:
            raise ValueError("Weights must be non-negative and sum to a positive value.")
        if np.any(e < 0):
            raise ValueError("Emissions must be non-negative.")

        # Normalize weights if not summing to 1.0
        w_norm = w / np.sum(w)
        intensities = e / r
        waci_val = float(np.sum(w_norm * intensities))
        total_footprint = float(np.sum(e * w_norm))

        return PortfolioCarbonResult(
            waci=float(waci_val),
            total_carbon_footprint=total_footprint,
            carbon_intensity_clean=_at_or_below(waci_val, paris_aligned_threshold),
        )

    @staticmethod
    def stress_test_carbon_tax(
        revenue: float,
        ebit: float,
        interest_expense: float,
        scope1_emissions: float,
        scope2_emissions: float,
        carbon_price_per_ton: float,
        pass_through_rate: float = 0.50,
        covenant_interest_floor: float = 2.50,
    ) -> CarbonTaxStressResult:
        """
        Stress tests a company's operating margin, EBIT, and interest coverage under
        a shadow or statutory carbon price shock ($/tCO2e).

        Model: net cost = (Scope 1 + Scope 2) * price * (1 - pass_through_rate), deducted from
        EBIT. Including Scope 2 is a conservative modelling choice (many carbon taxes apply
        to Scope 1 only; pass Scope 2 = 0 for that case). Returned "_pct" fields are
        fractions (0.25 = 25%).

        Units: emissions times price must be in the same money unit as revenue, EBIT and
        interest. Emissions in tCO2e give a liability in dollars, so pass financials in dollars;
        with financials in USD millions, pass emissions in million tCO2e.

        ``ebit_reduction_pct`` is the cost over |EBIT|, and ``None`` when EBIT is zero (a decline
        relative to zero is undefined). ``interest_coverage_after`` is EBIT after the cost over
        interest expense, and ``None`` when interest expense is zero; then no coverage covenant can
        be breached and ``is_covenant_at_risk`` is False. Otherwise the covenant is at risk when
        coverage is below the floor by more than a relative 1e-12, so coverage equal to the floor in
        decimal arithmetic (0.3 / 0.1 = 2.9999999999999996 against 3.0) is not a breach.

        Raises ``ValueError`` naming the input for a NaN or infinite input, a non-positive revenue,
        negative interest expense, emissions, carbon price or covenant floor, or a pass-through rate
        outside [0, 1]. EBIT may be negative.
        """
        _require_finite(
            revenue=revenue,
            ebit=ebit,
            interest_expense=interest_expense,
            scope1_emissions=scope1_emissions,
            scope2_emissions=scope2_emissions,
            carbon_price_per_ton=carbon_price_per_ton,
            pass_through_rate=pass_through_rate,
            covenant_interest_floor=covenant_interest_floor,
        )
        if revenue <= 0:
            raise ValueError(f"revenue must be positive, got {revenue}.")
        _require_non_negative(
            interest_expense=interest_expense,
            scope1_emissions=scope1_emissions,
            scope2_emissions=scope2_emissions,
            carbon_price_per_ton=carbon_price_per_ton,
            covenant_interest_floor=covenant_interest_floor,
        )
        if not (0.0 <= pass_through_rate <= 1.0):
            raise ValueError(f"pass_through_rate must be in [0, 1], got {pass_through_rate}.")

        taxable_emissions = scope1_emissions + scope2_emissions
        gross_liability = taxable_emissions * carbon_price_per_ton
        # Net cost absorbed by the firm after passing some share to customers
        net_carbon_cost = gross_liability * (1.0 - pass_through_rate)

        ebit_margin_before = ebit / revenue
        ebit_after = ebit - net_carbon_cost
        ebit_margin_after = ebit_after / revenue
        # cost / |EBIT| directly: (ebit - ebit_after) / |ebit| is the same value but cancels when
        # the cost is small next to EBIT (measured in docs/validation/sustainability.md).
        ebit_reduction_pct = net_carbon_cost / abs(ebit) if ebit != 0 else None

        coverage_after: float | None
        if interest_expense > 0:
            coverage_after = ebit_after / interest_expense
            covenant_at_risk = not _at_or_below(covenant_interest_floor, coverage_after)
        else:
            coverage_after, covenant_at_risk = None, False

        return CarbonTaxStressResult(
            carbon_price_per_ton=carbon_price_per_ton,
            total_taxable_emissions=taxable_emissions,
            gross_carbon_liability=float(gross_liability),
            pass_through_rate=pass_through_rate,
            net_carbon_expense=float(net_carbon_cost),
            ebit_margin_before_pct=float(ebit_margin_before),
            ebit_margin_after_pct=float(ebit_margin_after),
            ebit_reduction_pct=ebit_reduction_pct,
            interest_coverage_after=coverage_after,
            is_covenant_at_risk=covenant_at_risk,
        )

    @staticmethod
    def evaluate_slb_covenant(
        bond: SustainabilityLinkedBond,
        reported_emissions: float,
    ) -> SLBCovenantResult:
        """
        Evaluates whether a Sustainability-Linked Bond (SLB) achieved its Sustainability
        Performance Target (SPT) or triggers the penalty coupon step-up (ICMA SLB
        Principles, 2023). The penalty is the annual extra interest: notional * step-up.

        Raises ``ValueError`` if ``reported_emissions`` is NaN, infinite or negative; the bond's
        terms are checked when the ``SustainabilityLinkedBond`` is built.
        """
        _require_finite(reported_emissions=reported_emissions)
        _require_non_negative(reported_emissions=reported_emissions)
        reduction = (bond.baseline_emissions - reported_emissions) / bond.baseline_emissions
        # Compare on the emissions level, with a tiny relative tolerance, so a target that is
        # met exactly is not missed through floating-point rounding (e.g. 3 -> 2.4 at 20%).
        threshold = bond.baseline_emissions * (1.0 - bond.target_reduction_pct)
        spt_achieved = reported_emissions <= threshold * (1.0 + 1e-12)

        if spt_achieved:
            active_coupon = bond.base_coupon_rate
            penalty_outflow = 0.0
        else:
            step_up_rate = bond.step_up_bps / 10000.0
            active_coupon = bond.base_coupon_rate + step_up_rate
            penalty_outflow = bond.notional * step_up_rate

        return SLBCovenantResult(
            spt_achieved=spt_achieved,
            realized_reduction_pct=float(reduction),
            target_reduction_pct=bond.target_reduction_pct,
            active_coupon_rate=float(active_coupon),
            annual_interest_penalty=float(penalty_outflow),
        )
