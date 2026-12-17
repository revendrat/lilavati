"""Journal entries and the trial balance (`lilavati.core.journal`).

No published worked example is used: the clearest one (OpenStax, Principles of Accounting Vol. 1, the
"Printing Plus" entries) is licensed CC BY-NC-SA 4.0 and its terms exclude ingestion into AI offerings,
so it is not copied here. The references are instead:

- an illustrative example written for this test (Example Co.; synthetic, not a real company), with every
  balance computed by hand in the comments;
- the double-entry definitions evaluated in exact rational arithmetic (`fractions.Fraction`) on seeded
  random journals, written here independently of the module;
- planted faults of the kinds a reviewer looks for, each checked for the reason it is reported.

Run as a script to print the figures quoted on docs/validation/journal.md.
"""

from __future__ import annotations

import random
from decimal import Decimal
from fractions import Fraction

import pytest

from lilavati.core.journal import (
    Account,
    JournalEntry,
    JournalLine,
    check_entries,
    post,
    review_journal,
)

CHART = [
    Account(name="Cash", type="asset"),
    Account(name="Accounts Receivable", type="asset"),
    Account(name="Supplies", type="asset"),
    Account(name="Equipment", type="asset"),
    Account(name="Accumulated Depreciation", type="asset", contra=True),
    Account(name="Accounts Payable", type="liability"),
    Account(name="Notes Payable", type="liability"),
    Account(name="Common Stock", type="equity"),
    Account(name="Service Revenue", type="revenue"),
    Account(name="Rent Expense", type="expense"),
    Account(name="Wages Expense", type="expense"),
    Account(name="Depreciation Expense", type="expense"),
    Account(name="Dividends", type="dividends"),
]


def entry(entry_id: str, *lines: tuple[str, str | int, str | int]) -> JournalEntry:
    return JournalEntry(entry_id=entry_id, lines=[JournalLine(account=a, debit=d, credit=c) for a, d, c in lines])


# Example Co. (illustrative), one month.
EXAMPLE = [
    entry("1 shares issued for cash", ("Cash", "50000", 0), ("Common Stock", 0, "50000")),
    entry("2 equipment, part cash, part note", ("Equipment", "12000", 0), ("Cash", 0, "4000"),
          ("Notes Payable", 0, "8000")),
    entry("3 supplies on account", ("Supplies", "1250.50", 0), ("Accounts Payable", 0, "1250.50")),
    entry("4 services for cash", ("Cash", "7400", 0), ("Service Revenue", 0, "7400")),
    entry("5 services on account", ("Accounts Receivable", "3100.25", 0), ("Service Revenue", 0, "3100.25")),
    entry("6 rent paid", ("Rent Expense", "2000", 0), ("Cash", 0, "2000")),
    entry("7 wages paid", ("Wages Expense", "3600", 0), ("Cash", 0, "3600")),
    entry("8 collected from customers", ("Cash", "1500", 0), ("Accounts Receivable", 0, "1500")),
    entry("9 paid suppliers", ("Accounts Payable", "750.50", 0), ("Cash", 0, "750.50")),
    entry("10 depreciation", ("Depreciation Expense", "200", 0), ("Accumulated Depreciation", 0, "200")),
    entry("11 dividends paid", ("Dividends", "1000", 0), ("Cash", 0, "1000")),
]

# Balances by hand (debit positive):
#   Cash 50,000 - 4,000 + 7,400 - 2,000 - 3,600 + 1,500 - 750.50 - 1,000 = 47,549.50
#   Accounts Receivable 3,100.25 - 1,500 = 1,600.25; Supplies 1,250.50; Equipment 12,000
#   Accumulated Depreciation -200; Accounts Payable -(1,250.50 - 750.50) = -500; Notes Payable -8,000
#   Common Stock -50,000; Service Revenue -(7,400 + 3,100.25) = -10,500.25
#   Rent 2,000; Wages 3,600; Depreciation 200; Dividends 1,000
HAND = {"Cash": "47549.50", "Accounts Receivable": "1600.25", "Supplies": "1250.50", "Equipment": "12000",
        "Accumulated Depreciation": "-200", "Accounts Payable": "-500", "Notes Payable": "-8000",
        "Common Stock": "-50000", "Service Revenue": "-10500.25", "Rent Expense": "2000",
        "Wages Expense": "3600", "Depreciation Expense": "200", "Dividends": "1000"}
# Debit balances 47,549.50 + 1,600.25 + 1,250.50 + 12,000 + 2,000 + 3,600 + 200 + 1,000 = 69,200.25;
# credit balances 200 + 500 + 8,000 + 50,000 + 10,500.25 = 69,200.25.
# Assets 47,549.50 + 1,600.25 + 1,250.50 + 12,000 - 200 = 62,200.25
#   = liabilities 8,500 + equity 50,000 + revenue 10,500.25 - expenses 5,800 - dividends 1,000.


def test_example_trial_balance_matches_the_hand_calculation() -> None:
    assert check_entries(EXAMPLE, CHART) == []
    tb = post(EXAMPLE, CHART)
    assert {r.account: r.balance for r in tb.rows} == {k: Decimal(v) for k, v in HAND.items()}
    assert tb.total_debit_balances == tb.total_credit_balances == Decimal("69200.25")
    assert (tb.assets, tb.liabilities, tb.equity) == (Decimal("62200.25"), Decimal("8500"), Decimal("50000"))
    assert (tb.revenue, tb.expenses, tb.dividends) == (Decimal("10500.25"), Decimal("5800"), Decimal("1000"))
    assert tb.balances and tb.equation_holds and tb.abnormal_accounts == [] and tb.unknown_accounts == []
    review = review_journal(EXAMPLE, CHART, reported_trial_balance=HAND)
    assert review.clean


def test_exact_decimals_where_floats_would_not_balance() -> None:
    assert 0.1 + 0.2 != 0.3  # binary floats
    cents = entry("a", ("Rent Expense", 0.1, 0), ("Wages Expense", 0.2, 0), ("Cash", 0, 0.3))
    assert check_entries([cents], CHART) == []
    assert post([cents], CHART).balance_of("Cash") == Decimal("-0.3")


# --- planted faults ------------------------------------------------------------------------------

def test_transposed_amount_is_an_unbalanced_entry_named_with_its_difference() -> None:
    bad = [*EXAMPLE[:5], entry("6 rent paid", ("Rent Expense", "2000", 0), ("Cash", 0, "200")), *EXAMPLE[6:]]
    issues = check_entries(bad, CHART)
    assert [(i.entry_id, i.kind, i.difference) for i in issues] == [("6 rent paid", "unbalanced", Decimal("1800"))]
    tb = post(bad, CHART)
    assert not tb.balances
    assert tb.total_debit_balances - tb.total_credit_balances == Decimal("1800")
    assert tb.equation_holds is False


def test_reversed_entry_balances_but_leaves_an_abnormal_balance() -> None:
    # A cash sale recorded backwards (Dr revenue, Cr cash) balances, so no entry check can see it;
    # revenue is left with a debit balance: 3,100.25 - 7,400 = -4,299.75 of credit.
    bad = [*EXAMPLE[:3], entry("4 services for cash", ("Service Revenue", "7400", 0), ("Cash", 0, "7400")), *EXAMPLE[4:]]
    assert check_entries(bad, CHART) == []
    tb = post(bad, CHART)
    assert tb.balances and tb.equation_holds
    assert tb.abnormal_accounts == ["Service Revenue"]
    assert tb.balance_of("Service Revenue") == Decimal("4299.75")


def test_contra_account_with_a_debit_balance_is_abnormal() -> None:
    bad = [*EXAMPLE[:9], entry("10 depreciation", ("Accumulated Depreciation", "200", 0),
                               ("Depreciation Expense", 0, "200")), *EXAMPLE[10:]]
    assert post(bad, CHART).abnormal_accounts == ["Accumulated Depreciation", "Depreciation Expense"]


@pytest.mark.parametrize(("lines", "kind"), [
    ((("Cash", "100", 0),), "too_few_lines"),
    ((("Cash", "100", "100"), ("Rent Expense", "100", 0)), "both_sides"),
    ((("Cash", 0, 0), ("Rent Expense", "100", 0), ("Cash", 0, "100")), "no_amount"),
    ((("Revenue", 0, "100"), ("Cash", "100", 0)), "unknown_account"),
    ((("Cash", "-100", 0), ("Rent Expense", "100", 0)), "invalid_amount"),
    ((("Cash", float("nan"), 0), ("Rent Expense", "100", 0)), "invalid_amount"),
    ((("Cash", float("inf"), 0), ("Rent Expense", "100", 0)), "invalid_amount"),
    ((("Cash", "1e2", 0), ("Rent Expense", 0, "abc")), "invalid_amount"),
])
def test_each_line_fault_is_named(lines: tuple[tuple[str, object, object], ...], kind: str) -> None:
    e = JournalEntry(entry_id="x", lines=[JournalLine(account=a, debit=d, credit=c) for a, d, c in lines])  # type: ignore[arg-type]
    assert kind in [i.kind for i in check_entries([e], CHART)]


def test_unknown_account_keeps_its_posting_and_withholds_the_equation() -> None:
    bad = [*EXAMPLE, entry("12 sale", ("Cash", "10", 0), ("Revenue", 0, "10"))]
    tb = post(bad, CHART)
    assert tb.unknown_accounts == ["Revenue"] and tb.balance_of("Revenue") == Decimal("-10")
    assert tb.balances and tb.equation_holds is None and tb.assets is None


def test_reported_trial_balance_differences_are_named() -> None:
    reported = {**HAND, "Cash": "47459.50"}  # digits transposed
    del reported["Supplies"]
    review = review_journal(EXAMPLE, CHART, reported_trial_balance=reported)
    assert [(d.account, d.difference) for d in review.differences] == [
        ("Cash", Decimal("-90.00")), ("Supplies", Decimal("-1250.50"))]
    assert not review.clean


def test_duplicate_account_in_the_chart_is_refused() -> None:
    with pytest.raises(ValueError, match="listed twice"):
        post(EXAMPLE, [*CHART, Account(name="Cash", type="asset")])


# --- exact-arithmetic reference on random journals ---------------------------------------------

def _random_journal(rng: random.Random, n: int, unbalanced: bool) -> list[JournalEntry]:
    names = [a.name for a in CHART]
    out = []
    for i in range(n):
        k = rng.randint(1, 3)
        debit_amounts = [Fraction(rng.randint(1, 10_000_000), 100) for _ in range(k)]
        total = sum(debit_amounts)
        cut = Fraction(rng.randint(1, int(total * 100) - 1), 100) if total > Fraction(1, 100) else total
        credit_amounts = [cut, total - cut] if 0 < cut < total else [total]
        if unbalanced and i == n // 2:
            credit_amounts[0] += Fraction(1, 100)
        lines = [JournalLine(account=rng.choice(names), debit=str(Decimal(a.numerator) / a.denominator), credit=0)
                 for a in debit_amounts]
        lines += [JournalLine(account=rng.choice(names), debit=0, credit=str(Decimal(a.numerator) / a.denominator))
                  for a in credit_amounts]
        out.append(JournalEntry(entry_id=str(i), lines=lines))
    return out


def _fraction_balances(journal: list[JournalEntry]) -> dict[str, Fraction]:
    bal: dict[str, Fraction] = {a.name: Fraction(0) for a in CHART}
    for e in journal:
        for line in e.lines:
            bal[line.account] += Fraction(str(line.debit)) - Fraction(str(line.credit))
    return bal


@pytest.mark.parametrize("seed", range(20))
def test_random_journals_match_exact_rational_arithmetic(seed: int) -> None:
    rng = random.Random(seed)
    for unbalanced in (False, True):
        journal = _random_journal(rng, 50, unbalanced)
        exact = _fraction_balances(journal)
        tb = post(journal, CHART)
        assert {r.account: Fraction(r.balance) for r in tb.rows} == exact
        gap = sum(exact.values())
        assert tb.balances == (gap == 0) and (gap == Fraction(-1, 100)) is unbalanced  # an extra credit
        assert Fraction(tb.total_debit_balances - tb.total_credit_balances) == gap
        unbalanced_ids = [i.entry_id for i in check_entries(journal, CHART) if i.kind == "unbalanced"]
        assert unbalanced_ids == ([str(25)] if unbalanced else [])


if __name__ == "__main__":
    tb = post(EXAMPLE, CHART)
    print(f"Example Co.: {len(EXAMPLE)} entries, trial balance {tb.total_debit_balances} = {tb.total_credit_balances}, "
          f"assets {tb.assets}, equation holds: {tb.equation_holds}")
    worst = 0
    for seed in range(20):
        rng = random.Random(seed)
        for unbalanced in (False, True):
            j = _random_journal(rng, 50, unbalanced)
            exact = _fraction_balances(j)
            worst = max(worst, max(abs(Fraction(r.balance) - exact[r.account]) for r in post(j, CHART).rows))
    print(f"random journals: 40 journals of 50 entries, largest difference from exact rationals: {worst}")
