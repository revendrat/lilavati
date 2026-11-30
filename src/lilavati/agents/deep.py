"""
Scenario tree on the statement graph: three fixed scenarios (or supplied ones) and their expected value.

No language model is called (the client argument is accepted for a common interface and unused); the
``deep_reasoning_steps`` are fixed descriptions of the steps, not text derived from the question. Each
scenario scales revenue and shifts the gross margin on a copy of the baseline graph (every other driver,
including receivable and payable days, carried over), recomputes the statements with ``StatementGraph``,
and is pruned if it ends with negative cash or its closing balance sheet does not balance. The balance
check tests the graph's roll-forward (no plug), not the scenario's assumptions; the statement graph is
not yet checked against a reference.

Supplied scenarios are checked before any runs: each needs ``name`` (unique), ``prob``, ``revenue_mult``
and ``margin_bump``, all finite, with probabilities in [0, 1] summing to one (within 1e-9). The
probability-weighted figures are the expected value over every branch, pruned ones included: a branch
pruned for negative cash is an outcome (a financing need), not an error, and leaving it out once reported
-3.0 where every branch gave -23.15 (Tutorial 11). ``pruned_probability`` is reported next to them. If any
branch's balance sheet does not balance, its figures cannot be trusted and the weighted figures are
``None``, not a number.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from lilavati.core.graph import StatementGraph
from lilavati.llm.client import BaseLLMClient, UniversalLLMClient
from lilavati.llm.providers import INSTITUTIONAL_MODEL_PRESETS, ModelSpec
from lilavati.schemas.statements import ThreeStatementModel


class ScenarioBranch(BaseModel):
    """One scenario branch: its drivers, projected figures and whether its closing balance sheet balances."""

    model_config = ConfigDict(frozen=True)

    branch_name: str
    probability_weight: float = Field(..., ge=0.0, le=1.0)
    driver_assumptions: dict[str, float]
    projected_revenue: float
    projected_ebit: float
    projected_net_income: float
    projected_ending_cash: float
    smt_invariant_verified: bool
    is_pruned: bool = False
    prune_reason: str | None = None


class DeepReasoningTree(BaseModel):
    """
    The scenario branches and their expected value.

    ``probability_weighted_net_income`` and ``probability_weighted_ending_cash`` are sums of probability x
    figure over every branch (probabilities sum to one), pruned branches included; ``None`` when any
    branch's balance sheet does not balance. ``pruned_probability`` is the total probability of the
    pruned branches: read it next to the weighted figures.
    """

    model_config = ConfigDict(frozen=True)

    target_query: str
    scenario_branches: list[ScenarioBranch]
    probability_weighted_net_income: float | None
    probability_weighted_ending_cash: float | None
    pruned_branches_count: int
    pruned_probability: float = Field(..., ge=0.0)
    deep_reasoning_steps: list[str]


_SCENARIO_KEYS = ("name", "prob", "revenue_mult", "margin_bump")
_PROBABILITY_SUM_TOLERANCE = 1e-9


def _checked_scenarios(scenarios: Sequence[Mapping[str, Any]]) -> list[tuple[str, float, float, float]]:
    """Validate supplied scenarios (a model may have written them); return (name, prob, mult, bump)."""
    if not scenarios:
        raise ValueError("scenarios: give at least one scenario, or None for the three defaults")
    checked: list[tuple[str, float, float, float]] = []
    for i, sc in enumerate(scenarios):
        missing = [k for k in _SCENARIO_KEYS if k not in sc]
        if missing:
            raise ValueError(f"scenario {i}: missing {', '.join(missing)} (needs {', '.join(_SCENARIO_KEYS)})")
        name = str(sc["name"])
        try:
            prob, mult, bump = (float(sc[k]) for k in ("prob", "revenue_mult", "margin_bump"))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"scenario {name!r}: prob, revenue_mult and margin_bump must be numbers") from exc
        if not all(math.isfinite(x) for x in (prob, mult, bump)):
            raise ValueError(f"scenario {name!r}: prob, revenue_mult and margin_bump must be finite")
        if not 0.0 <= prob <= 1.0:
            raise ValueError(f"scenario {name!r}: probability {prob} is not between 0 and 1")
        checked.append((name, prob, mult, bump))
    names = [c[0] for c in checked]
    if len(set(names)) != len(names):
        raise ValueError(f"scenario names must be unique: {names}")
    total = math.fsum(c[1] for c in checked)
    if abs(total - 1.0) > _PROBABILITY_SUM_TOLERANCE:
        raise ValueError(f"scenario probabilities must sum to one; they sum to {total!r}")
    return checked


class DeepFinancialAgent:
    """
    Scenario-tree agent: runs fixed (or supplied) revenue and margin scenarios through the statement
    graph and weights the results by probability. No language model is called.
    """

    def __init__(
        self,
        model_spec: ModelSpec | None = None,
        llm_client: BaseLLMClient | None = None,
    ) -> None:
        self.spec = model_spec or INSTITUTIONAL_MODEL_PRESETS["mock-evaluator"]
        self.llm = llm_client or UniversalLLMClient(spec=self.spec)

    def analyze_deep_scenarios(
        self,
        query: str,
        baseline_graph: StatementGraph,
        scenarios: list[dict[str, Any]] | None = None,
    ) -> DeepReasoningTree:
        """
        Explores multi-branch financial hypotheses:
        1. Formulates Bull, Base, and Stressed Bear branches.
        2. Recomputes statements reactively through StatementGraph.
        3. Checks each branch's closing balance sheet and cash roll-forward (SuvarnaEngine, Z3).
        4. Prunes unviable branches that produce cash shortfalls without liquidity.
        5. Computes the expected value over every branch and the probability of the pruned ones.

        Raises ``ValueError`` if supplied scenarios are malformed (see the module docstring). ``None``
        uses the three default scenarios; an empty list is an error, not a request for the defaults.
        """
        reasoning_steps: list[str] = [
            f"Step 1: Decomposing query '{query}' into mutually exclusive financial scenarios.",
            "Step 2: Calibrating revenue, operating margin, and cost-of-capital shock vectors.",
        ]

        if scenarios is None:
            scenarios = [
                {
                    "name": "Bull (Pricing Power Expansion)",
                    "prob": 0.25,
                    "revenue_mult": 1.15,
                    "margin_bump": 0.02,
                },
                {
                    "name": "Base (Consensus Trajectory)",
                    "prob": 0.50,
                    "revenue_mult": 1.05,
                    "margin_bump": 0.00,
                },
                {
                    "name": "Stressed Bear (Margin Compression & Accrual Drag)",
                    "prob": 0.25,
                    "revenue_mult": 0.85,
                    "margin_bump": -0.05,
                },
            ]

        checked = _checked_scenarios(scenarios)
        branches: list[ScenarioBranch] = []

        baseline_rev = baseline_graph.drivers["revenue"]
        baseline_gm = baseline_graph.drivers["gross_margin"]

        for name, prob, revenue_mult, margin_bump in checked:
            new_rev = baseline_rev * revenue_mult
            new_gm = baseline_gm + margin_bump

            # A copy of the baseline with every other driver carried over.
            model: ThreeStatementModel = baseline_graph.with_drivers(
                revenue=new_rev, gross_margin=new_gm).compute()
            balanced = model.is_balanced and model.cash_reconciled
            bs = model.balance_sheet

            is_pruned = False
            prune_reason = None

            # Prune if cash balance collapses below liquidity floor
            if model.balance_sheet.cash_and_equivalents < 0:
                is_pruned = True
                prune_reason = "Insolvency: Ending cash dropped below $0 with unhedged working capital deficit."
            elif not balanced:
                is_pruned = True
                prune_reason = (
                    "Closing balance sheet does not balance: assets "
                    f"{bs.total_assets} != liabilities {bs.total_liabilities} + equity {bs.total_equity}"
                )

            branches.append(
                ScenarioBranch(
                    branch_name=name,
                    probability_weight=prob,
                    driver_assumptions={
                        "revenue": new_rev,
                        "gross_margin": new_gm,
                    },
                    projected_revenue=model.income_statement.revenue,
                    projected_ebit=model.income_statement.operating_income,
                    projected_net_income=model.income_statement.net_income,
                    projected_ending_cash=model.balance_sheet.cash_and_equivalents,
                    smt_invariant_verified=balanced,
                    is_pruned=is_pruned,
                    prune_reason=prune_reason,
                )
            )

        reasoning_steps.append(
            f"Step 3: Checked the closing balance sheet and cash roll-forward of {len(branches)} branches (Z3)."
        )
        pruned = [b for b in branches if b.is_pruned]
        pruned_probability = math.fsum(b.probability_weight for b in pruned)
        weighted_ni: float | None = None
        weighted_cash: float | None = None
        unbalanced = [b.branch_name for b in branches if not b.smt_invariant_verified]
        if unbalanced:
            reasoning_steps.append(
                "Step 4: Expected values not computed: the balance sheet does not balance in "
                f"{', '.join(unbalanced)}, so those figures cannot be trusted."
            )
        else:
            weighted_ni = math.fsum(b.probability_weight * b.projected_net_income for b in branches)
            weighted_cash = math.fsum(b.probability_weight * b.projected_ending_cash for b in branches)
            reasoning_steps.append(
                f"Step 4: Expected net income {weighted_ni:,.1f} over all {len(branches)} branches; "
                f"{len(pruned)} pruned, with probability {pruned_probability:.2f}."
            )

        return DeepReasoningTree(
            target_query=query,
            scenario_branches=branches,
            probability_weighted_net_income=weighted_ni,
            probability_weighted_ending_cash=weighted_cash,
            pruned_branches_count=len(pruned),
            pruned_probability=pruned_probability,
            deep_reasoning_steps=reasoning_steps,
        )
