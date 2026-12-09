"""Reference test for the statement graph (core/graph.py): an independent double-entry ledger.

No published three-statement worked example uses the graph's driver structure (receivable and payable
days, a gross margin, an SG&A ratio), so the reference here is the accounting itself, computed a
different way:

* every transaction of the period is posted as a balanced journal entry (debits = credits) to a
  general ledger opened at the graph's opening balance sheet; the closing balance sheet is the ledger's
  trial balance after closing the income-statement accounts to retained earnings;
* operating cash flow is built by the *direct* method, from the cash account's postings (receipts from
  customers less payments to suppliers, for SG&A, interest and tax), and compared with the graph's
  *indirect* method. IAS 7 (paragraphs 18-20) allows either method; both must give the same figure.
  Interest and tax paid are classified as operating (IAS 7.31-36 permit this).

The ledger books depreciation inside cost of sales, as the graph assumes (its income statement has no
separate depreciation line: gross margin and the SG&A ratio are taken to include it, as in income
statements that do not show depreciation separately, such as Apple's). Collections and supplier payments
are the amounts implied by the closing receivable and payable balances from the graph's day-count rule.
"""

from __future__ import annotations

from collections import defaultdict

import numpy as np
import pytest

from lilavati.core.graph import DAYS_IN_YEAR, StatementGraph


class Ledger:
    """A general ledger with debit-positive balances; every entry must balance."""

    def __init__(self) -> None:
        self.balances: dict[str, float] = defaultdict(float)
        self.cash_postings: list[tuple[str, float]] = []

    def post(self, memo: str, debits: dict[str, float], credits: dict[str, float]) -> None:
        assert sum(debits.values()) == pytest.approx(sum(credits.values()), rel=1e-15, abs=1e-12), memo
        for account, amount in debits.items():
            self.balances[account] += amount
            if account == "cash":
                self.cash_postings.append((memo, amount))
        for account, amount in credits.items():
            self.balances[account] -= amount
            if account == "cash":
                self.cash_postings.append((memo, -amount))


_ASSETS = ("cash", "receivables", "net_ppe", "other_assets")
_LIABILITIES = ("payables", "debt", "other_liabilities")
_EQUITY = ("common_equity", "retained_earnings")
_INCOME = ("revenue", "cost_of_sales", "sga", "interest", "tax")


def ledger_projection(d: dict[str, float]) -> dict[str, float]:
    """Post the period's transactions and return the closing balances and the direct-method cash flows."""
    led = Ledger()
    # Opening balances (credit-side accounts are negative in a debit-positive ledger).
    for account, value in (("cash", d["cash_start"]), ("receivables", d["opening_receivables"]),
                           ("net_ppe", d["initial_net_ppe"]), ("other_assets", d["other_assets"])):
        led.balances[account] += value
    for account, value in (("payables", d["opening_payables"]), ("debt", d["initial_debt"]),
                           ("other_liabilities", d["other_liabilities"]),
                           ("common_equity", d["initial_common_equity"]),
                           ("retained_earnings", d["opening_retained_earnings"])):
        led.balances[account] -= value
    assert sum(led.balances.values()) == pytest.approx(0.0, abs=1e-9)  # the opening trial balance

    revenue = d["revenue"]
    cost_of_sales = revenue * (1.0 - d["gross_margin"])
    sga = revenue * d["sga_ratio"]
    depreciation = d["depreciation"]
    closing_receivables = revenue / DAYS_IN_YEAR * d["dso_days"]
    closing_payables = cost_of_sales / DAYS_IN_YEAR * d["dpo_days"]

    led.post("credit sales", {"receivables": revenue}, {"revenue": revenue})
    collections = d["opening_receivables"] + revenue - closing_receivables
    led.post("receipts from customers", {"cash": collections}, {"receivables": collections})
    # Cost of sales: the cash-cost part bought on credit, the depreciation part charged to PP&E.
    led.post("cost of sales", {"cost_of_sales": cost_of_sales},
             {"payables": cost_of_sales - depreciation, "net_ppe": depreciation})
    supplier_payments = d["opening_payables"] + (cost_of_sales - depreciation) - closing_payables
    led.post("payments to suppliers", {"payables": supplier_payments}, {"cash": supplier_payments})
    led.post("SG&A paid", {"sga": sga}, {"cash": sga})
    interest = d["initial_debt"] * d["interest_rate"]
    led.post("interest paid", {"interest": interest}, {"cash": interest})
    pre_tax = revenue - cost_of_sales - sga - interest
    tax = max(0.0, pre_tax * d["tax_rate"])
    led.post("tax paid", {"tax": tax}, {"cash": tax})
    led.post("capital expenditure", {"net_ppe": d["capex"]}, {"cash": d["capex"]})

    # Close the income-statement accounts to retained earnings.
    net_income = -sum(led.balances[a] for a in _INCOME)
    for account in _INCOME:
        amount = led.balances[account]
        if amount > 0:
            led.post(f"close {account}", {"retained_earnings": amount}, {account: amount})
        elif amount < 0:
            led.post(f"close {account}", {account: -amount}, {"retained_earnings": -amount})
    assert all(led.balances[a] == pytest.approx(0.0, abs=1e-9) for a in _INCOME)
    assert sum(led.balances.values()) == pytest.approx(0.0, abs=1e-9)  # the closing trial balance

    operating = {"receipts from customers", "payments to suppliers", "SG&A paid", "interest paid", "tax paid"}
    cfo_direct = sum(v for memo, v in led.cash_postings if memo in operating)
    cfi_direct = sum(v for memo, v in led.cash_postings if memo == "capital expenditure")
    b = led.balances
    return {
        "net_income": net_income,
        "cfo": cfo_direct,
        "cfi": cfi_direct,
        "cash": b["cash"],
        "receivables": b["receivables"],
        "net_ppe": b["net_ppe"],
        "payables": -b["payables"],
        "retained_earnings": -b["retained_earnings"],
        "total_assets": sum(b[a] for a in _ASSETS),
        "total_liabilities": -sum(b[a] for a in _LIABILITIES),
        "total_equity": -sum(b[a] for a in _EQUITY),
    }


def _graph_values(d: dict[str, float]) -> dict[str, float]:
    m = StatementGraph(**d).compute()
    i, c, b = m.income_statement, m.cash_flow_statement, m.balance_sheet
    assert m.is_balanced and m.cash_reconciled
    return {
        "net_income": i.net_income, "cfo": c.cfo, "cfi": c.cfi, "cash": b.cash_and_equivalents,
        "receivables": b.accounts_receivable, "net_ppe": b.net_ppe, "payables": b.accounts_payable,
        "retained_earnings": b.retained_earnings, "total_assets": b.total_assets,
        "total_liabilities": b.total_liabilities, "total_equity": b.total_equity,
    }


def _random_drivers(rng: np.random.Generator) -> dict[str, float]:
    """A random, balanced opening position and drivers, including loss years (tax floor at zero)."""
    revenue = float(rng.uniform(10, 1e6))
    receivables, ppe, other_a = (float(x) for x in rng.uniform(0, revenue, 3))
    payables, debt, other_l, common = (float(x) for x in rng.uniform(0, revenue, 4))
    cash = float(rng.uniform(0, revenue))
    retained = cash + receivables + ppe + other_a - (payables + debt + other_l + common)  # may be negative
    return {
        "revenue": revenue, "gross_margin": float(rng.uniform(-0.2, 0.9)), "sga_ratio": float(rng.uniform(0, 0.8)),
        "tax_rate": float(rng.uniform(0, 0.5)), "interest_rate": float(rng.uniform(0, 0.15)),
        "capex": float(rng.uniform(0, 0.3 * revenue)), "depreciation": float(rng.uniform(0, 0.2 * revenue)),
        "cash_start": cash, "initial_debt": debt, "initial_common_equity": common, "initial_net_ppe": ppe,
        "opening_receivables": receivables, "opening_payables": payables, "opening_retained_earnings": retained,
        "dso_days": float(rng.uniform(0, 120)), "dpo_days": float(rng.uniform(0, 120)),
        "other_assets": other_a, "other_liabilities": other_l,
    }


_HAND = {"revenue": 1000.0, "gross_margin": 0.40, "sga_ratio": 0.15, "tax_rate": 0.25, "interest_rate": 0.05,
         "capex": 50.0, "depreciation": 40.0, "cash_start": 100.0, "initial_debt": 200.0,
         "initial_common_equity": 300.0, "initial_net_ppe": 500.0, "opening_receivables": 120.0,
         "opening_payables": 60.0, "opening_retained_earnings": 150.0, "dso_days": 36.5, "dpo_days": 36.5,
         "other_assets": 30.0, "other_liabilities": 40.0}


def test_graph_equals_double_entry_ledger_on_the_hand_checked_case() -> None:
    ref = ledger_projection(_HAND)
    # Direct method: receipts 120 + 1000 - 100 = 1020; suppliers 60 + 560 - 60 = 560; SG&A 150;
    # interest 10; tax 60: CFO = 1020 - 560 - 150 - 10 - 60 = 240, the graph's indirect-method figure.
    assert ref["cfo"] == pytest.approx(240.0, abs=1e-12)
    got = _graph_values(_HAND)
    for key, value in ref.items():
        assert got[key] == pytest.approx(value, rel=1e-12, abs=1e-9), key


@pytest.mark.parametrize("seed", range(200))
def test_graph_equals_double_entry_ledger_on_random_cases(seed: int) -> None:
    d = _random_drivers(np.random.default_rng(seed))
    ref, got = ledger_projection(d), _graph_values(d)
    scale = max(abs(v) for v in d.values())
    for key, value in ref.items():
        assert got[key] == pytest.approx(value, rel=1e-12, abs=1e-12 * scale), key


def test_the_ledger_comparison_catches_a_wiring_fault(monkeypatch: pytest.MonkeyPatch) -> None:
    # Operating cash flow without the change in payables: the graph's CFO and cash then differ from the
    # ledger by the payables change (60 / 365 x 73 = 120 at DPO 73, up 60 from the opening 60).
    monkeypatch.setattr(StatementGraph, "_operating_cash_flow",
                        lambda self, ni, dep, d_ar, d_ap: ni + dep - d_ar)
    d = {**_HAND, "dpo_days": 73.0}
    m = StatementGraph(**d).compute()
    assert m.cash_flow_statement.cfo == pytest.approx(ledger_projection(d)["cfo"] - 60.0, abs=1e-9)
    assert m.is_balanced is False and m.cash_reconciled is False
