# Tutorial 16: A Credit Dashboard an Agent Can Question (FINOS Workspace)

**Who this is for:** AI and agent engineers who want people to see an engine's result and question it in one
place, credit analysts who will read the dashboard, and students building a first agent interface; a session
in a course on AI in finance.
**Time:** about 30 minutes for Steps 1 to 5, which need no Docker. **Cost:** free (no API calls). Step 6 needs
Docker, and the Workspace agent needs a model key of your own.

> **What was tested.** The backend was checked against the
> [FINOS Workspace](https://workspace.finos.org/) v0.1.0 documentation and its own JSON Schema for
> `widgets.json`, and its MCP tools were called over HTTP. It has **not** been run inside a Workspace
> deployment: Step 6 follows Workspace's documentation. Workspace is a young FINOS Labs project (v0.1.0 is dated
> 23 December 2026), so its contract may change.

## Learning objectives

1. Serve an engine's result as a dashboard widget and as an MCP tool from one backend.
2. Give an agent rows to read instead of HTML, and link a widget to the tool behind it.
3. Test that a widget and its tool cannot disagree.
4. Use a range check to answer "what if", and see why the smallest cure leaves no headroom.

## Where this fits

[Tutorial 01](01_build_your_first_financial_agent.md) checks covenants and computes a Merton default probability in
Python. This tutorial puts the same engines in front of a reader and an agent. The engines are
`lilavati.core.invariants` ([validation](../validation/invariants.md)) and `lilavati.core.fixed_income`
([validation](../validation/fixed_income.md)); other frameworks are on the [integrations](../integrations.md) page.

## 1. The workflow

A credit analyst opens a dashboard and asks: "Which covenant does the borrower breach, and what cures it?" The
model reads the widget's rows and picks a tool; the tool computes; the engine's validation status travels with
every figure. The model does no arithmetic.

FINOS Workspace is a self-hosted web app. A **backend** is a small web server that describes its widgets in
`/widgets.json` and its dashboards in `/apps.json`. Ours, `examples/integrations/finos_workspace.py`, also serves
Līlāvatī's fixed-income MCP tools at `/mcp` over streamable HTTP, the only MCP transport Workspace accepts
(the `lilavati-mcp-*` commands use stdio).

| Widget | Shows | Linked MCP tool |
| :--- | :--- | :--- |
| Covenant headroom | net leverage and interest coverage against their limits | `check_covenants_over_ranges` |
| Smallest curing repayment | the least debt repayment that meets both covenants | `find_minimum_debt_repayment` |
| Merton default probability | risk-neutral default probability, distance to default, spread | `evaluate_credit_risk_merton` |

The borrower is illustrative, not a real company.

## 2. What the agent reads

A widget returns HTML for people. With `raw=true` the same address returns rows, so the agent reads numbers
instead of markup. No server is needed to try it:

```python title="desk.py"
"""Ask the backend for a widget's rows, in process."""

import pandas as pd
from fastapi.testclient import TestClient

from examples.integrations.finos_workspace import WIDGETS, create_app

client = TestClient(create_app(), base_url="http://localhost:9100")
BORROWER = {p["paramName"]: p["value"] for p in WIDGETS["covenant_headroom"]["params"]}  # illustrative


def rows(widget: str, **changes: float) -> pd.DataFrame:
    reply = client.get("/" + WIDGETS[widget]["endpoint"], params={**BORROWER, **changes, "raw": "true"})
    reply.raise_for_status()
    return pd.DataFrame(reply.json()["results"])
```

```python
from desk import BORROWER, rows

print(BORROWER)
print(rows("covenant_headroom").drop(columns="validation_status").to_string(index=False))
print(rows("covenant_cure").to_string(index=False))
```

```text
{'total_debt': 420.0, 'cash': 60.0, 'ebitda': 90.0, 'interest_expense': 30.0, 'max_net_leverage': 3.5, 'min_interest_coverage': 3.0}
         covenant  value  limit  headroom  complies
     net leverage    4.0    3.5      -0.5     False
interest coverage    3.0    3.0       0.0      True
                measure  value         unit validation_status
     required repayment  45.00 USD millions reference-checked
     net leverage after   3.50        times reference-checked
interest coverage after   3.36        times reference-checked
```

Net leverage is (420 − 60) / 90 = 4.0 against a limit of 3.5: a breach. Coverage is 90 / 30 = 3.0, exactly at its
minimum, which complies. Repaying 45m brings net debt to 315m, 3.5 times EBITDA.

## 3. The link between a widget and its tool

`mcp_tool` in `widgets.json` names the tool that answers questions about a widget and says which input fills
which argument (`$cash` is the widget's `cash` input):

```python
import json

from examples.integrations.finos_workspace import WIDGETS, apps

print(json.dumps(WIDGETS["covenant_cure"]["mcp_tool"], indent=1))
print(apps("http://localhost:9100")[0]["mcpServers"][0]["url"])
```

```text
{
 "mcp_server": "Lilavati fixed income",
 "tool_id": "find_minimum_debt_repayment",
 "args": {
  "total_debt": "$total_debt",
  "cash": "$cash",
  "ebitda": "$ebitda",
  "interest_expense": "$interest_expense",
  "max_net_leverage": "$max_net_leverage",
  "min_interest_coverage": "$min_interest_coverage"
 }
}
http://localhost:9100/mcp
```

The server is declared in `apps.json`, so connecting the backend registers the widgets and the tools together,
and Workspace cites the widget when the agent calls its tool.

## 4. "What if EBITDA falls?"

The headroom widget is linked to the *range* tool. For the widget, the low and high ends of each range are
equal; the agent can widen them. Suppose the borrower makes the 45m repayment, so interest falls in proportion
to 30 × 375/420:

```python
from lilavati.mcp_servers.fixed_income_server import check_covenants_over_ranges

debt, cash, interest = 375.0, 60.0, 30.0 * 375 / 420
for low, high in [(90.0, 110.0), (85.0, 110.0)]:
    r = check_covenants_over_ranges(debt, debt, cash, cash, low, high, interest, interest,
                                    max_net_leverage=3.5, min_interest_coverage=3.0)
    print(f"EBITDA {low:.0f} to {high:.0f}: holds for all = {r['holds_for_all']}, violated = {r['violated']}")
```

```text
EBITDA 90 to 110: holds for all = True, violated = []
EBITDA 85 to 110: holds for all = False, violated = ['net leverage']
```

The smallest cure puts the borrower exactly at the limit, so any fall in EBITDA breaches again. A reader who
sees only "45m cures it" would miss that. The tool answers for every EBITDA in the range, not only its ends.

## 5. Check that the widget and the tool agree

A widget and a tool that compute the same thing in two places can drift apart. While this example was being
built, a first version passed the covenant inputs in the wrong order: the widget said "complies" while the tool
asked for 45m, on the same borrower. Two habits prevent it: the widget calls the *same function* as the tool, by
keyword, and a test compares them.

```python title="tests/test_agreement.py"
from desk import BORROWER, rows

from lilavati.mcp_servers.fixed_income_server import find_minimum_debt_repayment


def test_widget_shows_what_the_tool_returns() -> None:
    shown = rows("covenant_cure", ebitda=80).set_index("measure")["value"]
    tool = find_minimum_debt_repayment(**{**BORROWER, "ebitda": 80.0})
    assert shown["required repayment"] == tool["required_repayment"]


def test_no_breach_means_no_repayment() -> None:
    for ebitda in (80, 90, 103, 120):
        complies = rows("covenant_headroom", ebitda=ebitda)["complies"].all()
        assert complies == (rows("covenant_cure", ebitda=ebitda)["value"][0] == 0)
```

The repository's own `tests/test_finos_workspace.py` goes further: 60 random borrowers against exact fractions, the
linked tool called over HTTP, and the backend checked against Workspace's published contract.

## 6. Open it in Workspace

These steps follow Workspace's documentation; we have not run them (see the note at the top).

1. Install Workspace with its [quick start](https://workspace.finos.org/quick-start). It runs eight containers;
   the released images are built for x86-64 and run under emulation, more slowly, on Apple silicon.
2. Start the backend from this repository and leave it running:

   ```bash
   uv run python examples/integrations/finos_workspace.py
   ```

3. In Workspace, as an Admin or Developer: **Connections**, **Connect Backend**, endpoint URL
   `http://localhost:9100`, **Validate widgets** set to Yes, **Test**, then **Add**.
4. Open the app **Lilavati credit** and change EBITDA in one covenant widget; the other should follow, because
   the app groups their inputs.
5. With a model configured, ask the agent one of the app's suggested questions and check that the answer quotes
   the figures in the widget.

If you try this, please [open an issue](https://github.com/revendrat/lilavati/issues) with what you saw and
your Workspace version.

## What can go wrong

- **`0.0.0.0` out of habit.** The backend has no login. On macOS and Windows, Workspace reaches a server bound to
  `127.0.0.1` through `host.docker.internal`. On Linux it cannot, and Workspace's documentation says to listen on
  `0.0.0.0`; that opens the server to your network, so use a firewall rule, or bind to Docker's bridge address.
- **`authType: "none"`.** It looks reasonable and is not in the contract, which allows `oauth` or `token`.
  Leave the key out for a server with no login.
- **The MCP app mounted at `/`.** Workspace checks each widget's address with an `OPTIONS` request and reads 404 as
  "no such route". A mount at `/` answers 404 for addresses that do exist; add `/mcp` as its own route.
- **Two widgets, two borrowers.** Inputs of the same name are not shared between number inputs unless the app
  groups them. Without groups, one widget can show a breach for one borrower beside a cure for another.
- **HTML given to the agent.** Without `raw`, the agent reads markup.
- **Inputs that are not numbers.** NaN passes every comparison; the backend refuses NaN and infinity with HTTP 422.

## Using this with Claude Code and MCP

- Claude Code can use the same tools without Workspace: see [Using the MCP servers](../mcp-setup.md).
- Ask an assistant in this repository to add a widget. The `lilavati-dev` skill tells it to call the tool's own
  function, link the tool and extend the agreement test.

## Exercises

1. In Step 4, find the smallest repayment that keeps both covenants for any EBITDA from 80 to 110. (Which EBITDA
   decides it?)
2. Set `interest_expense` to 0. What does the coverage row show, and why is that better than infinity?
3. Add a bond widget linked to `analyze_bond`, with its row in the app's layout. Which contract tests fail
   first if you forget the link?
4. Break the backend by swapping two inputs in `covenant_cure`, and run `tests/test_finos_workspace.py`.
5. Explain why the Merton figure must not be read as a real-world default frequency.

## For instructors

- **Lab:** pairs build one widget each and exchange them; each writes the test that would catch the other's
  most likely mistake.
- **Discussion:** the dashboard says "complies" at exactly 3.0 times. What should a reader be shown about
  headroom, and who decides?
- **Assessment idea:** students receive a backend whose widget and tool disagree on some inputs, and must find
  the inputs and the cause.
