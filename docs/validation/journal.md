# Validation: journal entries and the trial balance (`core/journal.py`)

Added 2026-12-18. Tests: `tests/reference/test_journal_reference.py`. Running the test file as a
script prints the figures quoted here.

## What it checks

`check_entries` reports, per entry: debits that differ from credits (with the difference), fewer than two
lines, an account not in the chart, a line debited and credited at once, a line with no amount, and a
negative, non-finite or non-numeric amount. `post` builds the trial balance: each account's debits,
credits and balance (debit positive), the totals of debit and credit balances, accounts whose balance
is on the side opposite to their normal side (abnormal), and the group totals of the accounting equation
before closing (assets = liabilities + equity + revenue − expenses − dividends). `review_journal` also
compares a reported trial balance with the posted one, account by account.

Conventions: amounts are exact decimals; a float is read as the shortest decimal that prints the same
(0.1 is 0.1). Assets, expenses and dividends are debit-normal; liabilities, equity and revenue
credit-normal; a contra account (accumulated depreciation) has the opposite normal side and reduces its
group. Because every balanced entry adds equal debits and credits, the equation on posted balances holds
exactly when the trial balance balances and every account is in the chart; it is reported as a
consequence, not as a second check, and is `None` when an account is not in the chart.

Not checked: whether an entry records the right transaction (which accounts it should touch, the
period, whether revenue was earned), adjusting and closing entries, and any standard's recognition
rules. A reversed entry balances, so only the abnormal balance it may leave shows it.

## References and results

No published worked example is used. The clearest one found (OpenStax, *Principles of Accounting,
Volume 1*, the Printing Plus entries of chapter 3) is licensed CC BY-NC-SA 4.0 and its terms exclude
ingestion into AI offerings without permission, so it is not copied into this Apache-2.0 repository.
Readers can work through it themselves with the code.

| Check | Reference | Result | Status |
| :--- | :--- | :--- | :--- |
| An illustrative month of 11 entries (Example Co., synthetic): every balance, both totals (69,200.25), assets (62,200.25) and the group totals | hand calculation, shown in the test's comments | equal, exact | pass |
| 40 seeded random journals of 50 entries (20 with one entry off by 0.01) | the double-entry definitions in exact rational arithmetic (`fractions.Fraction`), written in the test | every balance equal (largest difference 0); the off entry named; the trial balance off by exactly −0.01 | pass |
| 0.10 + 0.20 against 0.30 | exact decimals (binary floats give 0.30000000000000004) | balances | pass |
| A transposed amount (2,000 against 200) | planted fault | entry named, difference 1,800; trial balance off by 1,800 | pass |
| A cash sale recorded backwards | planted fault | no entry issue (it balances); revenue left with an abnormal debit balance of 4,299.75 | pass |
| A reported trial balance with transposed digits (cash 47,459.50 for 47,549.50) and an account left out | planted fault | both accounts named with their differences (−90.00 and −1,250.50) | pass |
| Each line fault (one-line entry, both sides, no amount, unknown account, negative, NaN, infinite, text) | planted faults | each named | pass |

Four deliberate mutations of the module (no unbalanced-entry check, contra accounts ignored, floats
read as their binary value, accounts missing from a report ignored) each make a test fail.
