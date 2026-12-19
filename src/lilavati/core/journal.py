"""Journal entries: check each entry, post them to a trial balance, and compare a reported trial balance.

What a reviewer of bookkeeping checks first: every entry has debits equal to credits, every line names
a known account and sits on one side, and the trial balance built from the entries balances and agrees
with the one the preparer (or a model) reported.

Conventions:

- Amounts are exact decimals (`decimal.Decimal`), never binary floats: a float input is read as the
  shortest decimal that prints the same (``0.1`` is 0.1, so 0.10 + 0.20 balances 0.30 exactly). Strings
  and integers are read as written. NaN, infinite and negative amounts are rejected per line.
- Account types and their normal balance: assets, expenses and dividends (drawings) are debit-normal;
  liabilities, equity and revenue are credit-normal. A contra account (``contra=True``, e.g. accumulated
  depreciation) has the opposite normal side and reduces its group.
- A balance is signed, debit positive. Group totals use each group's normal side, so the accounting
  equation before closing reads Assets = Liabilities + Equity + Revenue - Expenses - Dividends.

What it does not do: decide whether an entry records the right transaction (which accounts a sale
should touch, or whether revenue was earned), adjusting or closing entries, or any standard's
recognition rules. Those are judgements for a human reviewer. Because every balanced entry adds equal
debits and credits, the accounting equation on posted balances holds exactly when the trial balance
balances and every account is known; it is reported as a consequence, not as a second check.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Literal

from pydantic import BaseModel, Field

AccountType = Literal["asset", "liability", "equity", "revenue", "expense", "dividends"]
DEBIT_NORMAL: frozenset[str] = frozenset({"asset", "expense", "dividends"})
ZERO = Decimal(0)

Amount = Decimal | int | float | str


class Account(BaseModel):
    name: str
    type: AccountType
    contra: bool = Field(default=False, description="normal side opposite to its type (e.g. accumulated depreciation)")

    @property
    def debit_normal(self) -> bool:
        return (self.type in DEBIT_NORMAL) != self.contra


class JournalLine(BaseModel):
    account: str
    debit: Amount = 0
    credit: Amount = 0


class JournalEntry(BaseModel):
    entry_id: str
    lines: list[JournalLine]
    entry_date: date | None = None
    memo: str = ""


IssueKind = Literal["unbalanced", "unknown_account", "both_sides", "no_amount", "invalid_amount", "too_few_lines"]


class EntryIssue(BaseModel):
    entry_id: str
    kind: IssueKind
    detail: str
    account: str | None = None
    difference: Decimal | None = Field(default=None, description="debits minus credits, for an unbalanced entry")


class TrialBalanceRow(BaseModel):
    account: str
    type: AccountType | None = Field(description="None for an account not in the chart")
    debits: Decimal
    credits: Decimal
    balance: Decimal = Field(description="debits minus credits (debit positive)")
    abnormal: bool = Field(description="the balance is on the side opposite to the account's normal side")


class TrialBalance(BaseModel):
    rows: list[TrialBalanceRow]
    total_debit_balances: Decimal
    total_credit_balances: Decimal
    balances: bool
    abnormal_accounts: list[str]
    unknown_accounts: list[str]
    assets: Decimal | None = Field(description="None when an account is not in the chart")
    liabilities: Decimal | None
    equity: Decimal | None
    revenue: Decimal | None
    expenses: Decimal | None
    dividends: Decimal | None
    equation_holds: bool | None = Field(description="Assets = Liabilities + Equity + Revenue - Expenses - "
                                        "Dividends; None when an account is not in the chart")

    def balance_of(self, account: str) -> Decimal:
        return next((r.balance for r in self.rows if r.account == account), ZERO)


class BalanceDifference(BaseModel):
    account: str
    posted: Decimal = Field(description="balance from the entries, debit positive")
    reported: Decimal | None = Field(description="the reported balance, debit positive; None if not reported")
    difference: Decimal = Field(description="reported minus posted")


class JournalReview(BaseModel):
    issues: list[EntryIssue]
    trial_balance: TrialBalance
    differences: list[BalanceDifference] = Field(default_factory=list,
                                                 description="accounts where a reported trial balance differs")

    @property
    def clean(self) -> bool:
        return not self.issues and self.trial_balance.balances and not self.differences


def to_decimal(value: Amount, what: str = "amount") -> Decimal:
    """An exact decimal for a money amount. Floats are read as the shortest decimal that prints the same."""
    if isinstance(value, bool):
        raise ValueError(f"{what} must be a number, got {value!r}")
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"{what} must be finite, got {value!r}")
        value = repr(value)
    try:
        out = Decimal(value)
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f"{what} must be a number, got {value!r}") from None
    if not out.is_finite():
        raise ValueError(f"{what} must be finite, got {value!r}")
    return out


def _chart(accounts: Iterable[Account]) -> dict[str, Account]:
    chart: dict[str, Account] = {}
    for a in accounts:
        if a.name in chart:
            raise ValueError(f"account {a.name!r} is listed twice in the chart")
        chart[a.name] = a
    return chart


def check_entries(entries: Iterable[JournalEntry], accounts: Iterable[Account]) -> list[EntryIssue]:
    """Every problem in every entry, in order. An entry with no issue has equal debits and credits, at
    least two lines, known accounts and one positive amount on one side of each line."""
    chart = _chart(accounts)
    issues: list[EntryIssue] = []
    for entry in entries:
        debits = credits = ZERO
        amounts_ok = True
        if len(entry.lines) < 2:
            issues.append(EntryIssue(entry_id=entry.entry_id, kind="too_few_lines",
                                     detail=f"entry {entry.entry_id} has {len(entry.lines)} line(s); "
                                            "a journal entry needs at least one debit and one credit."))
        for line in entry.lines:
            if line.account not in chart:
                issues.append(EntryIssue(entry_id=entry.entry_id, kind="unknown_account", account=line.account,
                                         detail=f"entry {entry.entry_id}: account {line.account!r} is not in the chart."))
            try:
                dr = to_decimal(line.debit, f"debit of {line.account!r}")
                cr = to_decimal(line.credit, f"credit of {line.account!r}")
            except ValueError as err:
                amounts_ok = False
                issues.append(EntryIssue(entry_id=entry.entry_id, kind="invalid_amount", account=line.account,
                                         detail=f"entry {entry.entry_id}: {err}."))
                continue
            if dr < 0 or cr < 0:
                amounts_ok = False
                issues.append(EntryIssue(entry_id=entry.entry_id, kind="invalid_amount", account=line.account,
                                         detail=f"entry {entry.entry_id}: {line.account!r} has a negative amount; "
                                                "use the other side instead."))
                continue
            if dr > 0 and cr > 0:
                issues.append(EntryIssue(entry_id=entry.entry_id, kind="both_sides", account=line.account,
                                         detail=f"entry {entry.entry_id}: {line.account!r} is both debited ({dr}) "
                                                f"and credited ({cr}) on one line."))
            elif dr == 0 and cr == 0:
                issues.append(EntryIssue(entry_id=entry.entry_id, kind="no_amount", account=line.account,
                                         detail=f"entry {entry.entry_id}: {line.account!r} has no amount."))
            debits += dr
            credits += cr
        if amounts_ok and debits != credits:
            issues.append(EntryIssue(entry_id=entry.entry_id, kind="unbalanced", difference=debits - credits,
                                     detail=f"entry {entry.entry_id}: debits {debits} and credits {credits} "
                                            f"differ by {debits - credits}."))
    return issues


def post(entries: Iterable[JournalEntry], accounts: Iterable[Account]) -> TrialBalance:
    """Post every line with a valid amount to its account and build the trial balance. Unknown accounts
    are kept (type None) so that nothing posted disappears; the equation is then None."""
    chart = _chart(accounts)
    debits: dict[str, Decimal] = dict.fromkeys(chart, ZERO)
    credits: dict[str, Decimal] = dict.fromkeys(chart, ZERO)
    for entry in entries:
        for line in entry.lines:
            try:
                dr, cr = to_decimal(line.debit), to_decimal(line.credit)
            except ValueError:
                continue  # reported by check_entries; nothing sensible to post
            if dr < 0 or cr < 0:
                continue
            debits[line.account] = debits.get(line.account, ZERO) + dr
            credits[line.account] = credits.get(line.account, ZERO) + cr

    rows: list[TrialBalanceRow] = []
    for name in debits:
        acct = chart.get(name)
        balance = debits[name] - credits[name]
        abnormal = acct is not None and balance != 0 and ((balance > 0) != acct.debit_normal)
        rows.append(TrialBalanceRow(account=name, type=acct.type if acct else None, debits=debits[name],
                                    credits=credits[name], balance=balance, abnormal=abnormal))
    total_dr = sum((r.balance for r in rows if r.balance > 0), ZERO)
    total_cr = sum((-r.balance for r in rows if r.balance < 0), ZERO)
    unknown = [r.account for r in rows if r.type is None]

    def group(kind: str) -> Decimal:
        sign = 1 if kind in DEBIT_NORMAL else -1  # each group on its own normal side; contra rows reduce it
        return sum((sign * r.balance for r in rows if r.type == kind), ZERO)

    kinds = ("asset", "liability", "equity", "revenue", "expense", "dividends")
    totals = {k: group(k) for k in kinds}
    holds = totals["asset"] == (totals["liability"] + totals["equity"] + totals["revenue"]
                                - totals["expense"] - totals["dividends"])
    known = not unknown  # with an account outside the chart, no group total can be trusted
    return TrialBalance(rows=rows, total_debit_balances=total_dr, total_credit_balances=total_cr,
                        balances=total_dr == total_cr, abnormal_accounts=[r.account for r in rows if r.abnormal],
                        unknown_accounts=unknown,
                        assets=totals["asset"] if known else None,
                        liabilities=totals["liability"] if known else None,
                        equity=totals["equity"] if known else None,
                        revenue=totals["revenue"] if known else None,
                        expenses=totals["expense"] if known else None,
                        dividends=totals["dividends"] if known else None,
                        equation_holds=holds if known else None)


def review_journal(entries: Iterable[JournalEntry], accounts: Iterable[Account],
                   reported_trial_balance: Mapping[str, Amount] | None = None) -> JournalReview:
    """Check the entries, post them, and compare a reported trial balance (account -> balance, debit
    positive) with the posted one, account by account. An account missing from the report counts as a
    difference unless its posted balance is zero."""
    entries = list(entries)
    accounts = list(accounts)
    issues = check_entries(entries, accounts)
    tb = post(entries, accounts)
    differences: list[BalanceDifference] = []
    if reported_trial_balance is not None:
        reported = {k: to_decimal(v, f"reported balance of {k!r}") for k, v in reported_trial_balance.items()}
        for name in dict.fromkeys([*(r.account for r in tb.rows), *reported]):
            posted = tb.balance_of(name)
            rep = reported.get(name)
            if rep is None and posted == 0:
                continue
            if rep is None or rep != posted:
                differences.append(BalanceDifference(account=name, posted=posted, reported=rep,
                                                     difference=(rep if rep is not None else ZERO) - posted))
    return JournalReview(issues=issues, trial_balance=tb, differences=differences)
