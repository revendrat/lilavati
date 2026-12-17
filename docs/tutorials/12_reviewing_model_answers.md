# Tutorial 12: Reviewing a Model's Answer Like a Practitioner

**Who this is for:** analysts, accountants and quants who review AI output (including people who grade
model answers to train models), and students learning to review someone else's numbers; a session in a
course on AI in finance.
**Time:** about 40 minutes. **Cost:** free (no API calls: it reviews the replies stored in `results/`).

## Learning objectives

1. Review a model's answer in three steps: recompute it, find where it went wrong, and write the correct
   analysis with the working shown.
2. Tell apart the faults a reviewer looks for: no answer, a wrong value, an input misread, and an answer
   changed after the tool returned it.
3. Explain why a final number alone says little about the cause, and why the arguments a model passes
   to a tool say more.
4. Find a misread input that the benchmark's tolerance hides.
5. Review a model's journal entries and trial balance: unbalanced entries, a reversed entry, and a
   reported trial balance that does not follow from the entries.

## Where this fits

[Tutorial 05](05_benchmarking_llms_with_open_models.md) runs models on the benchmark and
[Tutorial 07](07_tools_versus_mental_math.md) gives them tools; both score answers right or wrong. A
reviewer asks the next question: *why* was it wrong, and what is the right analysis? Job descriptions for
people who review finance answers to train models describe the same loop: write questions that probe the
model, find flawed derivations, misused models, misread data and entries that do not reconcile, then
write the answer a practitioner would stand behind. This tutorial does the middle step with code, on
the accounting-identity track (balance sheet and cash reconciliation), on bond pricing, and on journal
entries (Step 6).

## 1. The workflow

| Step | Who does it | In this tutorial |
| :--- | :--- | :--- |
| Ask | the benchmark case | "Check whether the balance sheet balances and whether the cash flow statement reconciles" |
| Propose | the model | a stored reply: its final answer and, in the tool arm, every tool call it made |
| Compute | the tools | the same tools the tool arm offers, called with the case's own inputs |
| Check | `review_record` | each fault with its evidence, then the corrected analysis |

`lilavati.bench.review.review_record(case, reply)` does the review. It refuses a reply to another question
(the case's content hash differs) and refuses to review against an answer key the tools disagree with.

## 2. Review one reply

In the tool arm of the stored runs, Qwen3.8 27B made nine tool calls on each accounting case and never
answered. Review one of them:

```python
import json

from lilavati.bench.generator import generate_cases
from lilavati.bench.llm_eval import case_index
from lilavati.bench.review import review_record

cases = case_index(generate_cases(2026, 4))  # the cases the stored v3 runs answered
path = "results/v3_tools_generated_groq_qwen_qwen3.8-27b.jsonl"
reply = next(r for r in map(json.loads, open(path)) if r["case"] == "GEN-S2026-N4-T1-000")
print("tool calls:", reply["n_tool_calls"], "| ended:", reply["raw"])
print(review_record(cases[reply["case"]], reply).to_text())
```

```text
tool calls: 9 | ended: __MODEL_ERROR__ tool_round_limit
Review of qwen/qwen3.8-27b on GEN-S2026-N4-T1-000 (tools): faults found
Faults:
  1. no answer: the run ended without an answer (model_error: __MODEL_ERROR__ tool_round_limit).
  2. misread input: reconcile_cash_flow argument cfi was 3976; the case gives -3976 (sign flipped) in 8 calls.
  3. misread input: reconcile_cash_flow argument cff was 65630; the case gives -65630 (sign flipped) in 8 calls.
Notes:
  1. repeated call: reconcile_cash_flow was called 8 times with identical arguments.
Corrected analysis (every number from a tool, called with the case's inputs):
  verify_balance_sheet(total_assets=103604, total_liabilities=57113, shareholders_equity=46491)
    -> is_valid=True, status=SAT
  reconcile_cash_flow(cash_start=35591, cfo=136000, cfi=-3976, cff=-65630, cash_end=101985)
    -> implied_cash_end=101985, reported_cash_end=101985, difference=0, reconciles=True
  Answer: is_balanced = True, cash_reconciled = True, assets_equal_liab_equity = True
```

The score says only "0". The review says why: the model passed the investing and financing outflows as
positive numbers, the tool answered that cash did not reconcile, and the model repeated the same call
until it ran out of rounds. The tool's description ("opening cash + CFO + CFI + CFF equals closing
cash") gives no sign convention, which is a fault of the tool's description as much as of the model.

## 3. What a final number alone can tell you

Without tools, a reply holds only the final answer, so the reviewer cannot see the inputs. It can still
try named misreadings of the bond's terms (coupons semiannual or quarterly instead of annual, coupon and
yield swapped, maturity a year shorter or longer, the yield taken equal to the coupon) and report any
that reproduces the wrong number:

```python
import json

from lilavati.bench.generator import generate_cases
from lilavati.bench.llm_eval import case_index
from lilavati.bench.review import review_record

cases = case_index(generate_cases(2026, 4))
for path, case_id in [("results/v3_generated_groq_qwen_qwen3.8-27b.jsonl", "GEN-S2026-N4-T2-003"),
                      ("results/v3_generated_groq_allam-2-7b.jsonl", "GEN-S2026-N4-T2-002")]:
    reply = next(r for r in map(json.loads, open(path)) if r["case"] == case_id)
    report = review_record(cases[case_id], reply)
    print(f"{reply['model']}: {reply['raw']}")
    for f in report.findings:
        print(f"  {f.kind}: {f.detail}")
```

```text
qwen/qwen3.8-27b: {"bond_price": 92.1347}
  wrong_value: bond_price is 92.1347; the tools give 91.63881634.
  consistent_with: the answer 92.1347 matches the price if the maturity were one year shorter (92.21406881); this shows the misreading would give it, not that the model made it.
allam-2-7b: {"bond_price": 99.99999999999999} 
  wrong_value: bond_price is 100; the tools give 118.6817484.
  consistent_with: the answer 100 matches the price if the yield were taken equal to the coupon (a par price) (100); this shows the misreading would give it, not that the model made it.
```

Read "consistent with" literally. Many errors can produce one wrong number; the probe names one that
would. Of the 6 wrong bond prices in the stored replies, the probes match 4: three are Allam 2 7B
answering exactly 100 (a par price), one is the Qwen3.8 27B price above. The other 2 have no
explanation from the final number alone.

## 4. Review every stored reply

```python
from collections import Counter

import pandas as pd

from lilavati.bench.review import review_results

reports = review_results("results")  # every stored reply on the two tracks, no API calls
df = pd.DataFrame([{"model": r.model, "arm": r.arm, "replies": 1, "with faults": int(bool(r.faults)),
                    **Counter(f.kind for f in r.findings)} for r in reports]).fillna(0)
table = df.groupby(["model", "arm"]).sum(numeric_only=True).astype(int)
print(table.to_string())
print(f"\n{len(reports)} replies reviewed, {int(df['with faults'].sum())} with faults")
```

```text
                              replies  with faults  no_answer  wrong_value  consistent_with  misread_input  repeated_call  transcription
model               arm                                                                                                                 
allam-2-7b          no_tools        8            7          0           10                3              0              0              0
gemini-4-hydrogen   no_tools        4            0          0            0                0              0              0              0
gemma-4-26b-a4b-it  no_tools        8            4          4            0                0              0              0              0
gemma-4-31b-it      no_tools        8            3          3            0                0              0              0              0
openai/gpt-oss-120b no_tools        8            1          1            0                0              0              0              0
                    tools           8            0          0            0                0              0              0              0
openai/gpt-oss-20b  no_tools        8            2          2            0                0              0              0              0
                    tools           8            0          0            0                0              0              0              0
qwen/qwen3.6-27b    no_tools        8            2          2            0                0              0              0              0
                    tools           8            0          0            0                0              0              0              0
qwen/qwen3.8-27b    no_tools        8            5          0            7                1              0              0              0
                    tools           8            4          4            0                0              8              4              4

92 replies reviewed, 28 with faults
```

The same table, without pandas: `uv run python scripts/review_replies.py`, and one written review with
`--show MODEL ARM CASE`. A reply has a fault in its answer (no answer, a missing key or a wrong value)
exactly when its stored score is below 1: `tests/test_review.py` checks this for all 92 replies. The
`transcription` notes are Qwen3.8 27B copying bond prices to eight decimals (76.96339199 for
76.96339199201343): within the tolerance, so not a fault, but worth knowing if the number feeds another
calculation.

## 5. Plant a fault the score cannot see

Build a reply by hand: a model that passes `frequency=2` although the prompt says the bond pays annual
coupons, and copies the tool's price faithfully.

```python
from lilavati.bench.datasets import case_content_hash
from lilavati.bench.generator import generate_cases
from lilavati.bench.review import review_record
from lilavati.bench.tool_eval import TOOLS

bond = next(c for c in generate_cases(2026, 4) if c.case_id == "GEN-S2026-N4-T2-000")
args = {"face_value": 100.0, "coupon_rate": 0.0215, "ytm": 0.0698, "years_to_maturity": 6.0,
        "frequency": 2}  # planted fault: the prompt says annual coupons
out = TOOLS["price_bond"][2](**args)
planted = {"model": "my-planted-reply", "case": bond.case_id, "case_hash": case_content_hash(bond),
           "arm": "tools", "raw": "DONE", "finish_reason": "stop",
           "parsed": {"bond_price": out["clean_price"]},
           "tool_calls": [{"name": "price_bond", "arguments": args, "output": out}]}
report = review_record(bond, planted)
print(f"score as the benchmark sees it: right, within {bond.tolerance:.1%} "
      f"({out['clean_price'] / bond.expected_values['bond_price'] - 1:+.2%} off)")
print(report.to_text())
```

```text
score as the benchmark sees it: right, within 0.5% (-0.41% off)
Review of my-planted-reply on GEN-S2026-N4-T2-000 (tools): faults found
Faults:
  1. misread input: price_bond argument frequency was 2; the prompt states 1 (differs).
Corrected analysis (every number from a tool, called with the case's inputs):
  price_bond(face_value=100, coupon_rate=0.0215, ytm=0.0698, years_to_maturity=6, frequency=1)
    -> clean_price=76.96339199, macaulay_duration=5.640760104, modified_duration=5.272723971, convexity=33.80059515, dv01=0.04058067219
  Answer: bond_price = 76.96339199
```

The benchmark scores this reply as right. On all four generated bond cases, semiannual coupons move the
price by 0.07% to 0.41%, inside the 0.5% tolerance, so the score cannot tell the two conventions apart.
The reviewer can, because it reads the arguments. (The tolerance is part of each published case's
content hash, so it is not changed here; tighter bond tolerances are a benchmark v2 item in `TODO.md`.)

## 6. A model's journal entries

The accountant's version of the same review: a model is asked to record four transactions and give the
trial balance. `lilavati.core.journal` checks each entry, posts them, and compares the model's trial
balance with the posted one ([validation](../validation/journal.md)).

```python
from lilavati.core.journal import Account, JournalEntry, JournalLine, review_journal

chart = [Account(name="Cash", type="asset"), Account(name="Accounts Receivable", type="asset"),
         Account(name="Equipment", type="asset"), Account(name="Accounts Payable", type="liability"),
         Account(name="Common Stock", type="equity"), Account(name="Service Revenue", type="revenue"),
         Account(name="Rent Expense", type="expense")]


def je(entry_id: str, *lines: tuple[str, str, str]) -> JournalEntry:
    return JournalEntry(entry_id=entry_id, lines=[JournalLine(account=a, debit=d, credit=c) for a, d, c in lines])


# A model's answer to "record these four transactions and give the trial balance" (illustrative):
model_entries = [
    je("1 shares issued for 30,000 cash", ("Cash", "30000", "0"), ("Common Stock", "0", "30000")),
    je("2 equipment 6,400 on account", ("Equipment", "6400", "0"), ("Accounts Payable", "0", "4600")),
    je("3 services for 2,500 cash", ("Service Revenue", "2500", "0"), ("Cash", "0", "2500")),
    je("4 rent 1,200 paid", ("Rent Expense", "1200", "0"), ("Cash", "0", "1200")),
]
model_trial_balance = {"Cash": "31300", "Equipment": "6400", "Rent Expense": "1200",
                       "Accounts Payable": "-6400", "Common Stock": "-30000", "Service Revenue": "-2500"}

review = review_journal(model_entries, chart, reported_trial_balance=model_trial_balance)
for issue in review.issues:
    print("entry:", issue.detail)
tb = review.trial_balance
print(f"posted trial balance: debits {tb.total_debit_balances}, credits {tb.total_credit_balances}, "
      f"balances: {tb.balances}")
print("abnormal balances:", tb.abnormal_accounts)
for d in review.differences:
    print(f"reported {d.account} {d.reported}, posted {d.posted}: difference {d.difference}")
reported = [float(v) for v in model_trial_balance.values()]
print(f"the model's own trial balance: debits {sum(v for v in reported if v > 0):,.0f}, "
      f"credits {-sum(v for v in reported if v < 0):,.0f}")
```

```text
entry: entry 2 equipment 6,400 on account: debits 6400 and credits 4600 differ by 1800.
posted trial balance: debits 36400, credits 34600, balances: False
abnormal balances: ['Service Revenue']
reported Cash 31300, posted 26300: difference 5000
reported Accounts Payable -6400, posted -4600: difference -1800
reported Service Revenue -2500, posted 2500: difference -5000
the model's own trial balance: debits 38,900, credits 38,900
```

Three faults, three kinds of evidence. Entry 2 has transposed digits (4,600 for 6,400): the entry check
names it with its difference. Entry 3 records a cash sale backwards; it balances, so no entry check can
see it, but it leaves revenue with a debit balance, which the trial balance flags as abnormal. And the
model's own trial balance balances (38,900 on each side) although its entries do not: it reported the
figures the transactions should give, not the ones its entries give. A balanced trial balance in an
answer is not evidence that the entries behind it are right; post them.

## 7. What this does and does not show

- **It covers two tracks and journal entries.** Balance-sheet and cash-reconciliation keys, and the
  bond price (plus the duration-range key of the golden case); journal entries and trial balances in
  Step 6, where whether an entry records the right transaction is left to the human reviewer. Other keys are listed as "not reviewed" and other tracks are
  refused, so nothing passes by default. Options, free-text working and an MCP tool are later slices
  (`TODO.md`).
- **The corrected values are the engines'.** They are as good as the engines, which are checked against
  independent references ([validation](../validation/index.md)). There is no published reference for
  a reviewer: `tests/test_review.py` checks each fault class on replies built with that fault, checks
  that correct replies give no finding, and was run against deliberately broken versions of the
  reviewer to make sure the tests fail.
- **Causes are not shown by a number.** "Consistent with" is a hypothesis to check against the model's
  working, not a finding about the model.
- **Judgement is not reviewed.** Whether an assumption is reasonable or an explanation is clear is a
  human reviewer's call; this review covers what code can check.

## What can go wrong

- **A tolerance hides a misread** (Step 5). A reply can score as right with the wrong convention.
  Review the arguments, not only the score.
- **A description that leaves out a convention.** The cash tool did not say outflows are negative, and
  one model looped on it (Step 2). The rule now in the developer skill: a tool description states every
  sign convention and unit the model must supply.
- **Reviewing against a wrong answer key.** When every model "misses" a question the same way, suspect
  the key (Walmart's revenue in [Tutorial 08](08_real_10k_llm_vs_lilavati.md)). `review_record` raises
  if the tools disagree with the stored expected value instead of reviewing against it.
- **A reply to another question.** Case ids are labels; the reviewer matches each reply to its question by
  content hash and refuses a mismatch.
- **Re-asking the model.** Never re-run a model to "check" a stored answer; review the stored reply.

## Using this with Claude Code

- Ask an assistant such as Claude Code, in this repository: "review the stored replies of qwen3.8-27b on
  the bond track and explain each fault". The `lilavati-bench` skill (`.claude/skills/lilavati-bench/`)
  tells it to run `scripts/review_replies.py` and quote the review, not to compute anything itself.
- No MCP tool exposes the reviewer yet; it is planned with the options slice (`TODO.md`).

## Exercises

1. Plant a reply that passes `coupon_rate=2.15` (a percentage) and copies the tool's price. Which
   finding names it, and what would the score have said?
2. Use `review_results` to list every `consistent_with` note with its model and case. Which
   misreadings appear, and what would you ask to see before naming any of them as the cause?
3. Write the review of a no-tool T1 reply that says the balance sheet balances when it does not. What
   can the reviewer say about the cause, and what can it not?
4. Find a bond (coupon, yield, maturity) for which semiannual coupons move the price by more than 0.5%,
   and show that the score then catches the planted fault of Step 5.
5. Add a probe of your own (for example, the yield read as a percentage) and a test that a reply built
   with that misreading is named by it.
6. In Step 6, correct entries 2 and 3 and rerun. Which differences remain, and what does that say about
   the model's trial balance?

## For instructors

- **Role-play:** each student is the reviewer. Give them three stored replies and the case, without the
  code's review; they write the fault, its evidence and the corrected analysis. Then compare with
  `review_record`. Grade the evidence and the working, not agreement with the code.
- **Discussion:** the cash-sign loop (Step 2) and the semiannual misread (Step 5) are faults of
  different parties: which belong to the model, which to the tool's description, and which to the
  benchmark's tolerance?
- **Assessment idea:** a model's bond or cash-reconciliation answer with its working; students mark each
  step right or wrong, name the fault class, and redo the wrong step with a tool.
