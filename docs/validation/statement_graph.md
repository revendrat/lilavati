# Validation: statement graph (`core/graph.py`)

`StatementGraph` projects one year from an opening balance sheet and operating drivers: the income
statement, the cash flow statement (indirect method) and the closing balance sheet. The scenario tree
(`agents/deep.py`) and the research agent's scenarios (`agents/research.py`) run on it. Status:
**not reference-checked**. Its arithmetic is checked against hand calculations and, since 1 December
2026, against an independent double-entry ledger with a direct-method cash flow statement on 201 cases;
its balance check is shown to fail on a wiring fault. It has not been compared with a published worked
example: none found uses its driver structure.
Status of every engine: [validation status](status.md).

## What the balance check means

Every closing balance is rolled forward from its opening balance: cash by the cash flow statement,
receivables and payables from receivable and payable days, net PP&E by capex less depreciation, retained
earnings by net income. Nothing is plugged. Assets and liabilities plus equity are each summed from their
own lines, so `is_balanced` tests whether the cash flow statement captures every balance-sheet change.
It does not test whether the drivers are sensible. `cash_reconciled` compares closing cash from the cash
flow statement with the cash the balance sheet implies. In a projection that is the same test seen from
the other side, so a wiring fault fails both.

## Checks

Tests: `tests/test_graph.py` (hand calculations in the comments), `tests/test_advanced_agents.py`
(scenario tree and research agent).

| Check | Reference | Tolerance (measured) | Status |
| :--- | :--- | :--- | :--- |
| One-year projection: income statement, receivables and payables, CFO, closing balance sheet (assets 930 = 300 + 630) | hand calculation | rel 1e-6 (measured error 0.0 on all 15 values) | pass |
| A payables increase raises CFO; a loss year earns no tax credit and still balances | hand calculation | rel 1e-6 (measured error 0.0) | pass |
| The balance check fails on a wiring fault: CFO without the change in receivables is out by the change (−20) | hand calculation | rel 1e-6 | pass |
| An opening balance sheet that does not balance raises `ValueError` | n/a | float rounding (1e-12 of the largest input) | **fixed**: the graph added any balance-sheet gap to equity, so `is_balanced` held for any input (opening cash of 1e9 against debt of 200 and equity of 400 "balanced" with a plug of 999,999,974) |
| CFO includes the working-capital changes | n/a | n/a | **fixed**: CFO was net income plus depreciation while receivables and payables appeared on the balance sheet; the plug absorbed the difference (73.97 on the old test inputs) |
| Retained earnings roll forward | n/a | n/a | **fixed**: closing retained earnings were one year's net income; now opening plus net income |
| Scenario branches keep every baseline driver (Base branch ending cash 360.375) | hand calculation | rel 1e-6 | **fixed**: the scenario tree rebuilt each branch without receivable and payable days, so they were always 45 and 30 |
| A branch whose balance sheet does not balance is pruned | n/a | n/a | **fixed**: the pruning rule could not fire while the graph plugged equity |
| Research agent on Apple's FY2026 10-K: the scenarios open at the filing's balance sheet; Base ending cash = cash + NI + depreciation − capex + 0.05 × (payables − receivables) | the filing's reported lines (fixture) | rel 1e-12 | pass |
| Non-finite inputs, negative revenue, capex, depreciation, days or opening working capital, a tax rate outside [0, 1] | n/a | n/a | raise `ValueError` naming the input |

On the three real-filing fixtures (Apple, Microsoft and Nvidia FY2026), the opening balance sheets balance
exactly (assets − liabilities − equity = 0), and the test above holds for each. Net income in each
scenario is unchanged by the fix; ending cash now includes the working-capital term, which in the Base
branch is 0.05 × (payables − receivables): +1,921.75 for Apple (0.05 × (82,252 − 43,817), USD millions)
and −1,923.0 for Microsoft (0.05 × (42,416 − 80,876)).

## Independent double-entry ledger (1 December 2026)

Test: `tests/reference/test_statement_graph_reference.py`. The reference computes the same period a
different way. Every transaction (credit sales, receipts from customers, cost of sales bought on credit
with its depreciation charged to PP&E, payments to suppliers, SG&A, interest and tax paid, capital
expenditure) is posted as a balanced journal entry to a ledger opened at the graph's opening balance
sheet; the income-statement accounts are closed to retained earnings; the closing balance sheet is the
trial balance. Operating cash flow is built by the direct method from the cash account's postings, and
compared with the graph's indirect method; IAS 7 (paragraphs 18–20) allows either, and both must give
the same figure (interest and tax paid classified as operating, as IAS 7.31–36 permit).

| Check | Reference | Tolerance | Measured | Status |
| :--- | :--- | :--- | ---: | :--- |
| Hand-checked case: net income, CFO (direct: 1,020 − 560 − 150 − 10 − 60 = 240), CFI, every closing balance and total | ledger | rel 1e-12 | 0.0 | pass |
| 200 random cases (seeds 0–199): margins from −20% to 90%, loss years, negative opening retained earnings, DSO and DPO 0–120 days | ledger | rel 1e-12 of the largest input | 7.8e-16 | pass |
| A wiring fault (CFO without the change in payables) differs from the ledger by that change (60) and fails both checks | ledger | abs 1e-9 | | pass |

What this establishes: given its drivers, the graph's three statements are the double-entry consequence of
the period's transactions, and its indirect-method CFO equals the direct-method figure. What it does not
establish: that the drivers are realistic, or agreement with a published model. The ledger makes one
assumption explicit that the graph's docstring now states: there is no separate depreciation line, so
COGS and SG&A are taken to include depreciation. If a caller's margins exclude it, net income is
overstated by depreciation × (1 − tax rate).

## Not modelled

Debt is held at its opening value (no issuance or repayment), and there are no dividends or buybacks
(CFF = 0). Inventory, other assets and other liabilities are held at their opening values. Interest is on
opening debt. The tax charge is max(0, pre-tax income × rate). The research agent sets receivable and
payable days from the filing year and holds everything else on the balance sheet constant; its scenario
multipliers are assumptions and are listed in the dossier.

**Scenario tree (fixed 30 November 2026).** The tree's probability-weighted figures left out a pruned
branch together with its probability, and the probabilities were not checked: a weighted net income of
−3.0 over the branches kept, −23.15 over all of them ([Tutorial 11](../tutorials/11_scenario_agent_on_three_statements.md),
Step 4), 0.0 when every branch failed the balance check, and 0.9 + 0.9 accepted. Supplied scenarios are
now checked (required keys, finite values, probabilities in [0, 1] summing to one within 1e-9, unique
names); the weighted figures are the expected value over every branch, with `pruned_probability` next
to them, and `None` when any branch does not balance. Tests: expected values against hand calculations
of each branch (`tests/test_advanced_agents.py`: 181.03125 on the default scenarios, 94 with an
insolvent branch that the old code left out for 108).

**Open:** a check against a published three-statement worked example (the ledger above is an independent
computation, not a published value); dividends and debt flows.

Tutorial: [Tutorial 11](../tutorials/11_scenario_agent_on_three_statements.md) (the scenario agent on a
real 10-K, the graph by hand, a wiring fault that fails the check).
