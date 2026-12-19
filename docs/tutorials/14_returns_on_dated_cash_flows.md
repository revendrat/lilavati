# Tutorial 14: Returns on Dated Cash Flows (XNPV and XIRR)

**Who this is for:** analysts in investment banking, private equity, corporate finance and equity research
who check a deal's internal rate of return (their own, a colleague's or a model's), and students meeting
discounted cash flows for the first time; a session in a course on AI in finance.
**Time:** about 25 minutes. **Cost:** free (no API calls, no network).

## Learning objectives

1. Compute the net present value (XNPV) and internal rate of return (XIRR) of cash flows on irregular
   dates, and state the conventions behind each number.
2. Catch a model that ignores the dates and treats each cash flow as one year.
3. Recognise cash flows with more than one IRR, and decide with XNPV at the hurdle rate instead.

## Where this fits

[Tutorial 12](12_reviewing_model_answers.md) reviews a model's answer by recomputing it with tools, and
[Tutorial 13](13_checking_value_at_risk.md) does so for value at risk. This tutorial does the same for the
first number in most deal memos, the IRR. The engine is `lilavati.core.corporate_finance`
([validation](../validation/corporate_finance.md)); its day count comes from `lilavati.core.daycount`,
whose year fractions [Tutorial 07](07_tools_versus_mental_math.md) compares across conventions. Deal
arithmetic (accretion and dilution, sources and uses) will build on it (`TODO.md`).

## 1. The workflow

An agent is asked: "What IRR did this investment earn, and does it clear our 15% hurdle?" The model reads
the dated cash flows from the deal file and proposes the inputs; the tool computes; the residual check and
the count of sign changes gate the answer. The deal is illustrative: an investment with a follow-on
payment, a dividend and an exit (not a real company).

```python title="deal.py"
"""An illustrative investment: dated cash flows in USD (synthetic; not a real deal)."""

from datetime import date

DATES = [date(2021, 3, 15), date(2022, 10, 1), date(2023, 6, 30), date(2025, 12, 20)]
VALUES = [-2_000_000.0, -500_000.0, 150_000.0, 4_100_000.0]  # paid, follow-on, dividend, exit
```

## 2. XIRR and XNPV

```python
from deal import DATES, VALUES
from lilavati.core.corporate_finance import xirr, xnpv

result = xirr(VALUES, DATES)
print(f"XIRR:          {result.rate:.4%}")
print(f"unique:        {result.unique} ({result.sign_changes} sign change)")
print(f"XNPV at XIRR:  {result.xnpv_at_rate:.2e} USD (the residual the tool checked)")
print(f"XNPV at 12%:   {xnpv(0.12, VALUES, DATES):,.2f} USD")
print(f"XNPV at 15%:   {xnpv(0.15, VALUES, DATES):,.2f} USD")
```

```text
XIRR:          12.8751%
unique:        True (1 sign change)
XNPV at XIRR:  -4.66e-10 USD (the residual the tool checked)
XNPV at 12%:   84,046.87 USD
XNPV at 15%:   -188,805.60 USD
```

The rate is annual effective and time runs in days over 365 from the first date (Actual/365 Fixed, as in
Excel's XNPV and XIRR). The investment earned about 12.9% a year, below the 15% hurdle; XNPV at 15% is
negative, which says the same thing in dollars.

## 3. A model that ignores the dates

A common slip is to read four cash flows as four years: an ordinary IRR on periods 0, 1, 2 and 3. Put
the same values one year apart and compare:

```python
from datetime import timedelta

from deal import DATES, VALUES
from lilavati.core.corporate_finance import xirr

one_per_year = [DATES[0] + timedelta(days=365 * k) for k in range(len(VALUES))]
print(f"model (one flow a year): {xirr(VALUES, one_per_year).rate:.2%}")
print(f"tool (actual dates):     {xirr(VALUES, DATES).rate:.2%}")
print(f"years held:              {(DATES[-1] - DATES[0]).days / 365:.2f}")
```

```text
model (one flow a year): 21.06%
tool (actual dates):     12.88%
years held:              4.77
```

The exit came after 4.77 years, not 3, so the model's 21% clears the hurdle and the true 12.9% does not.
When reviewing a model's IRR, ask for the dates it used; a reply that gives an IRR without them cannot be
checked.

## 4. When there is more than one IRR

A project that ends with a large cost (closing a mine, restoring a site) changes sign twice. Here the
company pays 1.0m, receives 2.3m a year later and pays 1.32m to close the site a year after that:

```python
from datetime import date

import pandas as pd

from lilavati.core.corporate_finance import count_sign_changes, xirr, xnpv

dates = [date(2025, 1, 1), date(2026, 1, 1), date(2027, 1, 1)]
values = [-1_000_000.0, 2_300_000.0, -1_320_000.0]
print("sign changes:", count_sign_changes(values, dates))
try:
    xirr(values, dates)
except ValueError as err:
    print("xirr:", err)
profile = pd.DataFrame({"rate": [0.05, 0.10, 0.15, 0.20, 0.25]})
profile["XNPV (USD)"] = [round(xnpv(r, values, dates), 2) for r in profile["rate"]]
print(profile.to_string(index=False))
print("bracket (0, 0.15):", f"{xirr(values, dates, bracket=(0.0, 0.15)).rate:.4%}")
```

```text
sign changes: 2
xirr: the cash flows change sign 2 times and XNPV is zero at more than one rate (0.1, 0.2); the IRR is not unique. Pass a bracket to choose one, or use XNPV.
 rate  XNPV (USD)
 0.05    -6802.72
 0.10        0.00
 0.15     1890.36
 0.20        0.00
 0.25    -4800.00
bracket (0, 0.15): 10.0000%
```

Both 10% and 20% make XNPV zero (the dates are 365 days apart, so the rates are exact: −1.0 + 2.3/1.1 −
1.32/1.21 = 0). A model that reports "the IRR is 10%, below the 15% hurdle, reject" has picked one root
and applied a rule that does not hold here: at 15% the project adds 1,890 USD. The tool refuses to pick,
names both rates, and lets you choose one with `bracket`. For a decision, XNPV at the hurdle rate is
the number to report.

## 5. What this does and does not show

- **It shows** how to recompute a model's XNPV and XIRR with a stated day count, how to catch ignored
  dates, and how to see when an IRR is not unique.
- **It does not show** that the cash flows are the right ones: the tool takes what the model read from
  the deal file. Checking a figure against its source is [Tutorial 08](08_real_10k_llm_vs_lilavati.md)'s
  subject.
- **The checks** are against Excel's documented examples, exact 60-digit arithmetic and NumPy's
  polynomial roots ([validation](../validation/corporate_finance.md)).

## What can go wrong

- **Dates ignored** (Step 3): the commonest error; the IRR of 21% above was 12.9% with the dates.
- **Day count.** Excel's XNPV and XIRR use days over 365. Another system may use ACT/360 or ACT/ACT;
  name the convention (`convention=`) when you compare.
- **The first date is the valuation date.** As in Excel, no cash flow may be dated before the first one
  (the tool raises); XNPV is the value on that first date, not today.
- **More than one IRR** (Step 4): with more than one sign change the rate can be ambiguous, or absent
  (−100, +100, −100 a year apart has none). The tool raises rather than return an arbitrary root.
- **Signs.** Payments negative, receipts positive; flows that never change sign have no IRR.
- **A rate that is not a root.** The tool checks that XNPV at its rate is zero to 1e-9 of the size of
  the discounted flows and raises otherwise; a spreadsheet's #NUM! is the same signal.

## Using this with Claude Code

- Ask an assistant such as Claude Code, in this repository, to compute an IRR with
  `lilavati.core.corporate_finance.xirr` and to quote the dates, the day count and whether the rate is
  unique. No MCP tool exposes XNPV and XIRR yet (it would change the tool count the papers quote;
  `TODO.md`).
- The `lilavati-dev` skill holds the rules behind these checks (residual checks on solver output,
  conventions in the docstring, no arbitrary pick).

## Exercises

1. Move the exit in `deal.py` six months earlier. By how much does the XIRR change? Does it clear 15%?
2. Recompute Step 2 with `convention="ACT/360"`. Why is the rate lower?
3. Add a 300,000 USD payment in 2024 to `deal.py`. How many sign changes are there now, and is the rate
   still unique?
4. Find cash flows with three sign changes and three IRRs. Check each with `xnpv`.
5. Write a test that pins the XNPV of a two-flow investment to a hand calculation.

## For instructors

- **Lab:** give students a model's deal memo with an IRR computed on periods instead of dates; they
  recompute with the tools and write the reviewer's note.
- **Discussion:** Step 4's project has a positive XNPV at 15% and IRRs of 10% and 20%. Why does the IRR
  rule fail, and what should the memo report?
- **Assessment idea:** a set of cash flows with no IRR; students explain why and what to report instead.
