"""
Forensic Financial Accounting & Distress Detection Engine.

Implements:
1. The Beneish M-Score (8-variable model to detect earnings manipulation).
2. The Altman Z-Score (bankruptcy and financial distress prediction).
"""

from __future__ import annotations

import math

from pydantic import BaseModel, ConfigDict, Field

# Published cut-offs: Beneish (1999) flags M > -1.78; Altman (1968) zones < 1.81 and > 2.99.
BENEISH_THRESHOLD = -1.78
ALTMAN_DISTRESS_BELOW = 1.81
ALTMAN_SAFE_ABOVE = 2.99
# Relative tolerance for comparing a score with a cut-off, so that a score equal to the cut-off in
# decimal arithmetic is not pushed across it by float rounding (-1.7799999999999998 for -1.78).
THRESHOLD_REL_TOL = 1e-12


def _beyond(value: float, cutoff: float, *, above: bool) -> bool:
    """True if ``value`` is strictly above (or below) ``cutoff`` by more than the tolerance."""
    if math.isclose(value, cutoff, rel_tol=THRESHOLD_REL_TOL):
        return False
    return value > cutoff if above else value < cutoff


class BeneishMScoreResult(BaseModel):
    """Result of Beneish M-Score earnings manipulation analysis."""

    model_config = ConfigDict(frozen=True)

    m_score: float = Field(
        ...,
        description="Overall Beneish M-Score (values > -1.78 indicate high risk of manipulation)",
    )
    is_likely_manipulator: bool = Field(..., description="True if M-Score > -1.78")
    dsri: float = Field(..., description="Days Sales in Receivables Index")
    gmi: float = Field(..., description="Gross Margin Index")
    aqi: float = Field(..., description="Asset Quality Index")
    sgi: float = Field(..., description="Sales Growth Index")
    depi: float = Field(..., description="Depreciation Index")
    sgai: float = Field(..., description="Sales, General and Administrative expenses Index")
    lvgi: float = Field(..., description="Leverage Index")
    tata: float = Field(..., description="Total Accruals to Total Assets")
    neutralised_indices: dict[str, str] = Field(
        default_factory=dict,
        description="Indices set to 1.0 (neutral) because their ratio is undefined, with the reason. When "
                    "this is not empty the score is not the published model evaluated on these inputs.",
    )
    risk_assessment: str


class AltmanZScoreResult(BaseModel):
    """Result of Altman Z-Score credit distress prediction."""

    model_config = ConfigDict(frozen=True)

    z_score: float = Field(..., description="Altman Z-Score value")
    distress_zone: str = Field(
        ..., description="'Distress' (<1.81), 'Grey' (1.81-2.99), or 'Safe' (>2.99)"
    )
    working_capital_to_assets: float
    retained_earnings_to_assets: float
    ebit_to_assets: float
    market_equity_to_liabilities: float
    sales_to_assets: float


class ForensicEngine:
    """Deterministic calculations for financial forensics and solvency."""

    @staticmethod
    def calculate_beneish_m_score(
        revenue_t: float,
        revenue_t_minus_1: float,
        cogs_t: float,
        cogs_t_minus_1: float,
        receivables_t: float,
        receivables_t_minus_1: float,
        current_assets_t: float,
        current_assets_t_minus_1: float,
        ppe_t: float,
        ppe_t_minus_1: float,
        total_assets_t: float,
        total_assets_t_minus_1: float,
        depreciation_t: float,
        depreciation_t_minus_1: float,
        sga_t: float,
        sga_t_minus_1: float,
        long_term_debt_t: float,
        long_term_debt_t_minus_1: float,
        current_liabilities_t: float,
        current_liabilities_t_minus_1: float,
        net_income_t: float,
        cfo_t: float,
    ) -> BeneishMScoreResult:
        """
        Calculates the 8-variable Beneish M-Score (Beneish 1999, "The Detection of Earnings
        Manipulation", Financial Analysts Journal 55(5)):
        M = -4.84 + 0.920*DSRI + 0.528*GMI + 0.404*AQI + 0.892*SGI + 0.115*DEPI
            - 0.172*SGAI + 4.679*TATA - 0.327*LVGI
        A score above -1.78 flags a likely manipulator; a score within a relative 1e-12 of -1.78
        counts as equal to it (not flagged), so float rounding cannot flag a score that is exactly
        -1.78 in decimal arithmetic.

        Note: TATA here is the common cash-flow simplification (net income - CFO) / total assets,
        not the original balance-sheet accruals definition; scores can differ from published ones.

        Raises ``ValueError`` naming the input if any input is NaN or infinite, or if a denominator
        is not positive: revenue and total assets in either year, last year's receivables and SG&A,
        and PP&E + depreciation in either year. Four indices fall back to 1.0 (neutral) without
        saying so: GMI when this year's gross margin is zero, AQI when last year's denominator is
        zero, DEPI when this year's depreciation rate is not positive, LVGI when last year's
        leverage is not positive. Each such index is named, with the reason, in
        ``neutralised_indices`` and in the risk assessment; whether Beneish (1999) neutralises or
        excludes such firms is not yet confirmed (docs/validation/forensics.md).
        """
        inputs = {
            "revenue_t": revenue_t,
            "revenue_t_minus_1": revenue_t_minus_1,
            "cogs_t": cogs_t,
            "cogs_t_minus_1": cogs_t_minus_1,
            "receivables_t": receivables_t,
            "receivables_t_minus_1": receivables_t_minus_1,
            "current_assets_t": current_assets_t,
            "current_assets_t_minus_1": current_assets_t_minus_1,
            "ppe_t": ppe_t,
            "ppe_t_minus_1": ppe_t_minus_1,
            "total_assets_t": total_assets_t,
            "total_assets_t_minus_1": total_assets_t_minus_1,
            "depreciation_t": depreciation_t,
            "depreciation_t_minus_1": depreciation_t_minus_1,
            "sga_t": sga_t,
            "sga_t_minus_1": sga_t_minus_1,
            "long_term_debt_t": long_term_debt_t,
            "long_term_debt_t_minus_1": long_term_debt_t_minus_1,
            "current_liabilities_t": current_liabilities_t,
            "current_liabilities_t_minus_1": current_liabilities_t_minus_1,
            "net_income_t": net_income_t,
            "cfo_t": cfo_t,
        }
        for name, value in inputs.items():
            if not math.isfinite(value):
                raise ValueError(f"{name} must be a finite number, got {value}.")
        denominators = {
            name: inputs[name]
            for name in ("revenue_t", "revenue_t_minus_1", "receivables_t_minus_1", "sga_t_minus_1",
                         "total_assets_t", "total_assets_t_minus_1")
        }
        denominators["ppe_t + depreciation_t"] = ppe_t + depreciation_t
        denominators["ppe_t_minus_1 + depreciation_t_minus_1"] = ppe_t_minus_1 + depreciation_t_minus_1
        for name, value in denominators.items():
            if value <= 0:
                raise ValueError(
                    f"{name} must be positive (a Beneish index divides by it), got {value}."
                )

        # DSRI: Days Sales in Receivables Index
        dsri = (receivables_t / revenue_t) / (receivables_t_minus_1 / revenue_t_minus_1)

        # GMI: Gross Margin Index
        gm_t_minus_1 = (revenue_t_minus_1 - cogs_t_minus_1) / revenue_t_minus_1
        gm_t = (revenue_t - cogs_t) / revenue_t
        neutralised: dict[str, str] = {}
        if gm_t != 0:
            gmi = gm_t_minus_1 / gm_t
        else:
            gmi = 1.0
            neutralised["gmi"] = "this year's gross margin is zero, so the gross margin index is undefined"

        # AQI: Asset Quality Index
        denom_aqi = 1.0 - (current_assets_t_minus_1 + ppe_t_minus_1) / total_assets_t_minus_1
        numer_aqi = 1.0 - (current_assets_t + ppe_t) / total_assets_t
        if denom_aqi != 0:
            aqi = numer_aqi / denom_aqi
        else:
            aqi = 1.0
            neutralised["aqi"] = ("last year's 1 - (current assets + PP&E) / total assets is zero, so the asset "
                                  "quality index is undefined")

        # SGI: Sales Growth Index
        sgi = revenue_t / revenue_t_minus_1

        # DEPI: Depreciation Index
        depr_rate_t_minus_1 = depreciation_t_minus_1 / (ppe_t_minus_1 + depreciation_t_minus_1)
        depr_rate_t = depreciation_t / (ppe_t + depreciation_t)
        if depr_rate_t > 0:
            depi = depr_rate_t_minus_1 / depr_rate_t
        else:
            depi = 1.0
            neutralised["depi"] = ("this year's depreciation rate is not positive, so the depreciation index is "
                                   "undefined")

        # SGAI: Sales, General and Administrative Expenses Index
        sgai = (sga_t / revenue_t) / (sga_t_minus_1 / revenue_t_minus_1)

        # LVGI: Leverage Index
        leverage_t = (long_term_debt_t + current_liabilities_t) / total_assets_t
        leverage_t_minus_1 = (
            long_term_debt_t_minus_1 + current_liabilities_t_minus_1
        ) / total_assets_t_minus_1
        if leverage_t_minus_1 > 0:
            lvgi = leverage_t / leverage_t_minus_1
        else:
            lvgi = 1.0
            neutralised["lvgi"] = "last year's leverage is not positive, so the leverage index is undefined"

        # TATA: Total Accruals to Total Assets
        total_accruals = net_income_t - cfo_t
        tata = total_accruals / total_assets_t

        # Beneish M-Score Formula
        m_score = (
            -4.84
            + 0.920 * dsri
            + 0.528 * gmi
            + 0.404 * aqi
            + 0.892 * sgi
            + 0.115 * depi
            - 0.172 * sgai
            + 4.679 * tata
            - 0.327 * lvgi
        )

        is_manip = _beyond(m_score, BENEISH_THRESHOLD, above=True)
        assessment = (
            f"HIGH RISK (M-Score: {m_score:.2f} > -1.78): Financial statements exhibit patterns consistent with earnings manipulation."
            if is_manip
            else f"LOW RISK (M-Score: {m_score:.2f} <= -1.78): Financial reporting quality appears healthy."
        )
        if neutralised:
            names = ", ".join(name.upper() for name in neutralised)
            assessment += (f" Indices set to 1.0 (neutral) because their ratio is undefined: {names}; the score is "
                           "not the published model on these inputs.")

        return BeneishMScoreResult(
            m_score=float(m_score),
            is_likely_manipulator=is_manip,
            dsri=float(dsri),
            gmi=float(gmi),
            aqi=float(aqi),
            sgi=float(sgi),
            depi=float(depi),
            sgai=float(sgai),
            lvgi=float(lvgi),
            tata=float(tata),
            neutralised_indices=neutralised,
            risk_assessment=assessment,
        )

    @staticmethod
    def calculate_altman_z_score(
        working_capital: float,
        total_assets: float,
        retained_earnings: float,
        ebit: float,
        market_value_equity: float,
        total_liabilities: float,
        sales: float,
    ) -> AltmanZScoreResult:
        """
        Calculates the Altman Z-Score for manufacturing/corporate firms:
        Z = 1.2*X1 + 1.4*X2 + 3.3*X3 + 0.6*X4 + 0.999*X5

        Raises ``ValueError`` naming the input if any input is not finite (NaN or infinity), or if
        ``total_assets``, ``total_liabilities``, ``sales`` or ``market_value_equity`` is not positive.
        Zero total assets or total liabilities make the ratios undefined. Working capital, retained
        earnings and EBIT may be negative. Zones follow Altman (1968): below 1.81 distress, above
        2.99 safe, grey between, edges included; a score within a relative 1e-12 of an edge counts
        as at it, so float rounding (1.8099999999999998 for 1.81) cannot move it to another zone.
        """
        inputs = {
            "working_capital": working_capital,
            "total_assets": total_assets,
            "retained_earnings": retained_earnings,
            "ebit": ebit,
            "market_value_equity": market_value_equity,
            "total_liabilities": total_liabilities,
            "sales": sales,
        }
        for name, value in inputs.items():
            if not math.isfinite(value):
                raise ValueError(f"{name} must be a finite number, got {value}.")
        if total_assets == 0:
            raise ValueError(
                "total_assets must be non-zero: the Altman Z-score ratios X1, X2, X3 and X5 divide by it."
            )
        if total_liabilities == 0:
            raise ValueError(
                "total_liabilities must be non-zero: the Altman Z-score ratio X4 divides by it."
            )
        for name in ("total_assets", "total_liabilities", "sales", "market_value_equity"):
            if inputs[name] <= 0:
                raise ValueError(f"{name} must be positive, got {inputs[name]}.")
        x1 = working_capital / total_assets
        x2 = retained_earnings / total_assets
        x3 = ebit / total_assets
        x4 = market_value_equity / total_liabilities
        x5 = sales / total_assets

        z = 1.2 * x1 + 1.4 * x2 + 3.3 * x3 + 0.6 * x4 + 0.999 * x5

        if _beyond(z, ALTMAN_DISTRESS_BELOW, above=False):
            zone = "Distress"
        elif _beyond(z, ALTMAN_SAFE_ABOVE, above=True):
            zone = "Safe"
        else:
            zone = "Grey"

        return AltmanZScoreResult(
            z_score=float(z),
            distress_zone=zone,
            working_capital_to_assets=float(x1),
            retained_earnings_to_assets=float(x2),
            ebit_to_assets=float(x3),
            market_equity_to_liabilities=float(x4),
            sales_to_assets=float(x5),
        )
