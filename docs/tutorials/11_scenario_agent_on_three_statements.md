# Tutorial 11: What If Demand Falls? A Scenario Agent on a Three-Statement Graph

**Who this is for:** analysts and students who want an agent to answer "what if" questions with
statements that tie out, and agent engineers deciding what such an agent may compute itself; a session
in a course on AI in finance.
**Time:** about 40 minutes. **Cost:** free (no API calls, no network).

## Learning objectives

1. Run a scenario agent on a real 10-K, offline, and read what it returns: its branches, the balance
   check on each, and the inputs it assumed.
2. Build the one-year statement graph the agent runs on, from an opening balance sheet, and say where
   each closing line comes from.
3. Hand the agent your own scenarios, as a model would, and check them before it runs them.
4. Say what the balance check tests (the model's wiring) and what it does not (the assumptions), and
   make it fail with a wiring fault.
5. Check an agent's summary figure against its own branches.

## Where this fits

In an agent workflow the model reads, plans and writes; code computes and checks
([agent workflows](../agent-workflows.md)). For a "what if" question, the model's job is to turn the
question into driver changes (revenue down 15%, margin down 5 points). The statement graph projects the
three statements for each scenario, and the balance check decides whether a branch is kept.
[Tutorial 08, Step 6](08_real_10k_llm_vs_lilavati.md) runs the research dossier, which includes this
scenario tree; [Tutorial 03](03_forensic_accounting_and_adversarial_committee.md) checks a filing's own
statements before screening them. This tutorial opens the scenario part. The statement graph is
**not yet checked against a reference**: its arithmetic is hand-checked
([validation page](../validation/statement_graph.md)).

## Step 1: Ask the agent

`FinancialResearchAgent` reads the latest 10-K filed by a date and, among other things, runs three
scenarios on a one-year statement graph that opens at the filing's balance sheet. This runs offline on
verbatim excerpts of SEC's responses for Apple's FY2026 10-K, kept in `tests/fixtures/` (drop
`transport=` and set your SEC contact to go live, as in Tutorial 08):

```python
import json
from datetime import date

import httpx

from lilavati.agents.research import FinancialResearchAgent
from lilavati.agents.search import FinancialSearchAgent
from lilavati.connectors.edgar import EdgarClient

# Serve the verbatim SEC excerpts kept in tests/fixtures instead of the network.
files = {"/submissions/CIK0000320193.json": "tests/fixtures/aapl_submissions_subset.json",
         "/api/xbrl/companyfacts/CIK0000320193.json": "tests/fixtures/aapl_companyfacts_research_fy2026.json"}
sec = httpx.MockTransport(lambda r: httpx.Response(200, json=json.load(open(files[r.url.path]))))
agent = FinancialResearchAgent(search_agent=FinancialSearchAgent(
    edgar_client=EdgarClient(user_agent="offline excerpt", transport=sec)))

dossier = agent.conduct_deep_research("AAPL", as_of_date=date(2026, 11, 3))
i = dossier.inputs_usd_millions
print(dossier.filing.accession, "opening cash", f"{i['cash']:,.0f}", "(USD millions)")
for b in dossier.scenario_analysis.scenario_branches:
    print(f"{b.branch_name.split(' (')[0]:13} p={b.probability_weight:.2f}  revenue {b.projected_revenue:9,.0f}  "
          f"net income {b.projected_net_income:9,.0f}  cash {b.projected_ending_cash:9,.0f}  "
          f"balanced: {b.smt_invariant_verified}")
print([a for a in dossier.assumed_inputs if "scenario" in a][0][:96])
print("receivable days:", dossier.derived_inputs["scenario_dso_days"])
```

```text
0000320193-26-000026 opening cash 36,305 (USD millions)
Bull          p=0.25  revenue   550,659  net income   160,022  cash   202,780  balanced: True
Base          p=0.50  revenue   502,776  net income   137,761  cash   180,369  balanced: True
Stressed Bear p=0.25  revenue   407,009  net income    94,629  cash   136,376  balanced: True
scenario tree: Bull revenue x1.15 and margin +2 pts (p 0.25), Base x1.05 (p 0.50), Bear x0.85 an
receivable days: accounts_receivable / revenue x 365 (filing year)
```

Read it as an analyst would. The scenarios are assumptions, and the dossier lists them in
`assumed_inputs`; everything else comes from the filing, and each derived driver says how it was derived
(`derived_inputs`). Even the Bear branch ends the year with more cash than it started with (exercise 4).
Every branch balances. The Base figure, 180,369, is checked against a hand calculation in
`tests/test_advanced_agents.py::test_research_scenarios_open_at_the_filing_balance_sheet`. No language
model was called: this agent is deterministic code that a model-driven agent can call.

## Step 2: The graph under the agent

Every branch above is a `StatementGraph`: one year projected from an opening balance sheet and a set of
drivers. Nothing is plugged. Each closing line is rolled forward from its opening balance, so whether
the closing balance sheet balances is a real question. The rest of this tutorial uses an illustrative
company (round numbers, no real company), saved as a file so later steps can import it:

```python title="scenario_lab.py"
"""An illustrative company (not a real one) for Tutorial 11. USD millions; rates as decimals."""
from lilavati.core.graph import StatementGraph


def illustrative_company(graph_type: type[StatementGraph] = StatementGraph) -> StatementGraph:
    # Opening balance sheet. Assets: cash 100 + receivables 120 + net PP&E 500 + other 30 = 750.
    # Liabilities 60 + 200 + 40 = 300; equity 300 + retained earnings 150 = 450; 300 + 450 = 750.
    return graph_type(
        revenue=1000.0, gross_margin=0.40, sga_ratio=0.15, tax_rate=0.25, interest_rate=0.05,
        capex=50.0, depreciation=40.0,
        cash_start=100.0, opening_receivables=120.0, initial_net_ppe=500.0, other_assets=30.0,
        opening_payables=60.0, initial_debt=200.0, other_liabilities=40.0,
        initial_common_equity=300.0, opening_retained_earnings=150.0,
        dso_days=36.5, dpo_days=73.0,
    )


class ForgetsPayables(StatementGraph):
    """A wiring fault: operating cash flow without the change in payables."""

    def _operating_cash_flow(self, net_income: float, depreciation: float, change_receivables: float,
                             change_payables: float) -> float:
        return net_income + depreciation - change_receivables
```

Project one year:

```python
from scenario_lab import illustrative_company

graph = illustrative_company()
print("opening gap:", graph.opening_balance_gap())
m = graph.compute()
inc, cf, bs = m.income_statement, m.cash_flow_statement, m.balance_sheet
print(f"revenue {inc.revenue:.1f}  net income {inc.net_income:.1f}")
print(f"CFO {cf.cfo:.1f}  CFI {cf.cfi:.1f}  CFF {cf.cff:.1f}")
print(f"receivables {bs.accounts_receivable:.1f}  payables {bs.accounts_payable:.1f}  cash {bs.cash_and_equivalents:.1f}")
print(f"assets {bs.total_assets:.1f} = liabilities {bs.total_liabilities:.1f} + equity {bs.total_equity:.1f}")
print("balanced:", m.is_balanced, " cash reconciled:", m.cash_reconciled)
```

```text
opening gap: 0.0
revenue 1000.0  net income 180.0
CFO 300.0  CFI -50.0  CFF 0.0
receivables 100.0  payables 120.0  cash 350.0
assets 990.0 = liabilities 360.0 + equity 630.0
balanced: True  cash reconciled: True
```

Check it by hand. Net income is (1,000 × 0.40 − 150 − 200 × 0.05) × (1 − 0.25) = 180. Closing
receivables are 1,000 / 365 × 36.5 = 100 (down 20) and closing payables 600 / 365 × 73 = 120 (up 60),
so operating cash flow is 180 + 40 + 20 + 60 = 300 and cash 100 + 300 − 50 = 350. Net PP&E is
500 + 50 − 40 = 510, retained earnings 150 + 180 = 330. The two sides are summed from their own lines:
350 + 100 + 510 + 30 = 990 and (120 + 200 + 40) + (300 + 330) = 990.

The opening balance sheet must balance; the graph does not fix it for you:

```python
from scenario_lab import illustrative_company

try:
    illustrative_company().with_drivers(cash_start=150.0).compute()
except ValueError as e:
    print(e)
```

```text
The opening balance sheet does not balance: assets exceed liabilities plus equity by 50.0. Check cash_start, opening_receivables, initial_net_ppe and other_assets against opening_payables, initial_debt, other_liabilities, initial_common_equity and opening_retained_earnings.
```

## Step 3: One shock, on a copy

`with_drivers` returns a copy with every driver carried over and the changes applied; the baseline is
untouched. A scenario is one such copy:

```python
from scenario_lab import illustrative_company

graph = illustrative_company()
bear = graph.with_drivers(revenue=850.0, gross_margin=0.35)
m = bear.compute()
print("days carried over:", bear.drivers["dso_days"], bear.drivers["dpo_days"])
print(f"net income {m.income_statement.net_income:.1f}  CFO {m.cash_flow_statement.cfo:.1f}  "
      f"cash {m.balance_sheet.cash_and_equivalents:.1f}  balanced: {m.is_balanced}")
print("baseline untouched:", graph.drivers["revenue"])
```

```text
days carried over: 36.5 73.0
net income 120.0  CFO 245.5  cash 295.5  balanced: True
baseline untouched: 1000.0
```

Lower revenue releases working capital (receivables fall to 85), which is why operating cash flow falls
less than net income. The copy matters: the scenario tree once rebuilt each branch from a list of
constructor arguments that left out receivable and payable days, so every branch silently used 45 and
30 days (see "What can go wrong").

## Step 4: Your scenarios, as a model would hand them over

In an agent, a model turns "what if demand falls next year?" into scenarios. Below they are written by
hand, as the JSON a model would return. The tree is the gate for what the model hands over: it checks
names, numbers and that the probabilities sum to one before running anything. The branches go into a
pandas DataFrame, the usual tool for tabulating extracted or computed figures.

```python
import json

import pandas as pd

from lilavati.agents.deep import DeepFinancialAgent
from scenario_lab import illustrative_company

# What a model would hand over: the question turned into driver changes. Written by hand here.
proposal = json.loads("""[
  {"name": "Base",      "prob": 0.50, "revenue_mult": 1.00, "margin_bump":  0.00},
  {"name": "Price war", "prob": 0.30, "revenue_mult": 0.95, "margin_bump": -0.08},
  {"name": "Recession", "prob": 0.20, "revenue_mult": 0.80, "margin_bump": -0.05}
]""")

# A thinner company: less cash, heavier overheads, suppliers paid sooner (the opening still balances).
thin = illustrative_company().with_drivers(cash_start=40.0, opening_retained_earnings=90.0,
                                           sga_ratio=0.38, dpo_days=20.0)
agent = DeepFinancialAgent()
tree = agent.analyze_deep_scenarios("What if demand falls next year?", thin, proposal)

# One row per branch, as a pandas DataFrame.
branches = pd.DataFrame([b.model_dump() for b in tree.scenario_branches]).set_index("branch_name")
table = branches[["probability_weight", "projected_net_income", "projected_ending_cash",
                  "smt_invariant_verified", "is_pruned"]]
table.columns = ["p", "net income", "cash", "balanced", "pruned"]
print(table.round(2).to_string())
print(f"expected net income {tree.probability_weighted_net_income:.2f}, "
      f"expected cash {tree.probability_weighted_ending_cash:.2f}")
print(f"pruned {tree.pruned_branches_count} branch, probability {tree.pruned_probability:.2f}")
print("from the table:", round((table["p"] * table["net income"]).sum(), 2))

# The tree is the gate: a proposal whose probabilities do not sum to one is rejected, not weighted.
try:
    agent.analyze_deep_scenarios("What if demand falls next year?", thin,
                                 [dict(s, prob=0.9) for s in proposal])
except ValueError as e:
    print("rejected:", e)
```

```text
               p  net income   cash  balanced  pruned
branch_name                                          
Base         0.5         7.5  30.38      True   False
Price war    0.3       -67.0 -36.60      True    True
Recession    0.2       -34.0   4.49      True   False
expected net income -23.15, expected cash 5.11
pruned 1 branch, probability 0.30
from the table: -23.15
rejected: scenario probabilities must sum to one; they sum to 2.7
```

The price war runs out of cash: (950 × 0.32 − 361 − 10) = −67 of net income with no tax credit, and
cash 40 − 26.6 − 50 = −36.6. The tree prunes it, meaning it flags the branch as not viable without new
financing, but the branch stays in the expected value: running out of cash is an outcome, and the
expected net income, −23.15, is 0.5 × 7.5 + 0.3 × (−67.0) + 0.2 × (−34.0). Read it next to the
pruned probability, 0.30: almost a third of the outcomes need financing the model does not have. Until
30 November 2026 the tree left the pruned branch and its probability out and reported −3.0, which
hides the scenario that hurts most. The "from the table" line recomputes the expected value from the
DataFrame: check any agent's summary figure against its own branches this way.

## Step 5: What the balance check catches, and what it does not

A wiring fault: an operating cash flow that leaves out the change in payables (`ForgetsPayables` in
`scenario_lab.py`).

```python
from lilavati.agents.deep import DeepFinancialAgent
from scenario_lab import ForgetsPayables, illustrative_company

right = illustrative_company().compute().balance_sheet
m = illustrative_company(ForgetsPayables).compute()
bs = m.balance_sheet
print(f"assets {bs.total_assets:.1f}  liabilities + equity {bs.total_liabilities + bs.total_equity:.1f}  "
      f"gap {bs.total_assets - bs.total_liabilities - bs.total_equity:.1f}")
print("change in payables:", right.accounts_payable - 60.0)
print("balanced:", m.is_balanced, " cash reconciled:", m.cash_reconciled)
tree = DeepFinancialAgent().analyze_deep_scenarios("q", illustrative_company(ForgetsPayables))
print("pruned:", tree.pruned_branches_count, "of", len(tree.scenario_branches))
print(tree.scenario_branches[0].prune_reason)
print("expected net income:", tree.probability_weighted_net_income)
```

```text
assets 930.0  liabilities + equity 990.0  gap -60.0
change in payables: 60.0
balanced: False  cash reconciled: False
pruned: 3 of 3
Closing balance sheet does not balance: assets 975.375 != liabilities 373.4 + equity 675.375
expected net income: None
```

The gap is exactly the change that went missing, and the tree prunes every branch. A branch that does
not balance has figures that cannot be trusted, so the tree gives no expected value (`None`); until 30
November 2026 it reported 0.0, a number that looked computed. Before 27 November 2026 the graph added
any gap to equity, so this fault balanced.

The check tests the wiring, not the judgement. Absurd drivers balance perfectly well:

```python
from scenario_lab import illustrative_company

odd = illustrative_company().with_drivers(gross_margin=0.99, dso_days=0.0).compute()
print(f"net income {odd.income_statement.net_income:.1f}  balanced: {odd.is_balanced}")
```

```text
net income 622.5  balanced: True
```

A 99% gross margin with customers paying on delivery is consistent arithmetic and a poor forecast.
Whether a scenario is plausible is the analyst's call, or the model's, checked by a person.

## Step 6: Pin it in a test

Save as `tests/test_scenario_lab.py` (with `scenario_lab.py` in the repository root). Each expected
value is the hand calculation in Step 2, not the graph's own output:

```python title="tests/test_scenario_lab.py"
import pytest

from scenario_lab import ForgetsPayables, illustrative_company


def test_one_year_matches_the_hand_calculation() -> None:
    m = illustrative_company().compute()
    assert m.income_statement.net_income == pytest.approx(180.0)  # (400 - 150 - 10) x 0.75
    assert m.cash_flow_statement.cfo == pytest.approx(300.0)  # 180 + 40 + 20 + 60
    assert m.balance_sheet.cash_and_equivalents == pytest.approx(350.0)  # 100 + 300 - 50
    assert m.balance_sheet.total_assets == pytest.approx(990.0)
    assert m.is_balanced and m.cash_reconciled


def test_a_scenario_copy_keeps_every_driver() -> None:
    bear = illustrative_company().with_drivers(revenue=850.0)
    assert (bear.drivers["dso_days"], bear.drivers["dpo_days"]) == (36.5, 73.0)


def test_the_balance_check_fails_on_a_wiring_fault() -> None:
    m = illustrative_company(ForgetsPayables).compute()
    bs = m.balance_sheet
    assert not m.is_balanced and not m.cash_reconciled
    assert bs.total_assets - bs.total_liabilities - bs.total_equity == pytest.approx(-60.0)  # -change in payables
```

```bash
uv run pytest tests/test_scenario_lab.py    # 3 passed
```

## What can go wrong

- **A plug that makes every check pass.** Until 27 November 2026 the graph added the balance-sheet gap
  to equity, so `is_balanced` held for any input: an opening cash of 1e9 against debt of 200 and equity
  of 400 "balanced" with a plug of 999,999,974. The plug also hid that operating cash flow left out the
  working-capital changes. A check fed by the number it checks cannot fail; Step 5 shows this one can.
- **A copy that drops state.** The scenario tree rebuilt each branch from eleven named arguments and
  lost receivable and payable days, so every branch used 45 and 30. Copy with `with_drivers`, and test
  that a non-default driver survives (Step 6).
- **Weighted figures over part of the distribution.** Until 30 November 2026 the tree accepted
  probabilities that did not sum to one (0.9 + 0.9 gave 324 when each branch earned 180) and dropped a
  pruned branch with its probability, so its "probability-weighted" net income left out the worst
  scenario (−3.0 against −23.15 in Step 4). It now rejects a bad proposal and weights every branch.
  Report the pruned probability next to any expected value.
- **An opening balance sheet that does not balance.** The graph raises. The research agent builds its
  graph from the filing; if a filing's assets differ from liabilities plus equity (temporary equity,
  for example) it holds the difference as an other liability and says so in `assumed_inputs`.
- **Units.** One currency unit throughout (the research agent uses USD millions), rates and margins as
  decimals (0.40, not 40), receivable and payable days of a 365-day year.
- **Lines that are not modelled.** Debt, dividends, buybacks, inventory, other assets and other
  liabilities are held at their opening values, so financing cash flow is zero: a company that pays
  dividends will end the year with less cash than its branch shows. Tax is max(0, pre-tax income ×
  rate), so a loss earns no tax credit.
- **"Reasoning steps" that are not reasoning.** `DeepFinancialAgent` calls no model; its
  `deep_reasoning_steps` are fixed descriptions of what the code did. Do not present them as a model's
  analysis.

## Using this with Claude Code and MCP

- **From an AI assistant:** no MCP tool exposes the statement graph or the scenario tree yet (planned in
  `TODO.md`). An assistant such as Claude Code can run the code in this tutorial in the repository, or
  you can wrap `analyze_deep_scenarios` as a function tool in your own framework
  ([integrations](../integrations.md)). The filing's figures that feed a graph are available over MCP:
  `get_filing_figures` and `get_company_filing_statements` on `lilavati-mcp-corporate-filings`
  ([MCP setup](../mcp-setup.md)). Ask the assistant which branches were pruned before you read a weighted
  figure.
- **Contributing:** the [`lilavati-dev` skill](https://github.com/revendrat/lilavati/blob/main/.claude/skills/lilavati-dev/SKILL.md)
  holds the rules learned here (a check must not use a value derived from what it checks; copy an
  object's whole state).

## Exercises

1. Write a second wiring fault, operating cash flow without the depreciation add-back, and predict the
   gap before you run it.
2. In Step 4, set `dpo_days` back to 73. Is the price war still pruned? Why do longer payable days
   protect cash in a downturn?
3. From the Step 4 DataFrame, compute the expected net income over the kept branches only, with their
   probabilities rescaled to sum to one (pandas: filter on `pruned`, then divide by the kept `p`). Compare
   it with the tree's −23.15. Which would you put in front of a credit committee, and why?
4. In Step 1, why does the Bear branch end with more cash than Apple started with? Which line of the
   cash flow statement explains most of it?
5. Add a fourth scenario to Step 4, with probabilities that still sum to one, and add a test to Step 6
   that pins its net income from a hand calculation.

## For instructors

- **Discussion:** before 30 November 2026, Step 4's tree reported a weighted net income of −3.0 (the
  pruned branch and its probability left out), while across all its scenarios the figure is −23.15.
  Which is the expected value, what does the rescaled figure of exercise 3 answer instead, and what
  should an agent say when it prunes a branch?
- **Lab:** students give a model a "what if" question, have it return scenarios as JSON, validate the
  JSON (names, probabilities, ranges), run it through the tree and report each branch with its balance
  check. Grade the validation and the report, not the forecast.
- **Assessment idea:** hand out a projection whose closing balance sheet does not balance, and ask for
  the line that was left out and the size of the gap, before running anything.
