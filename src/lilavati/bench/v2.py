"""Līlāvatī-Bench v2: more templates, tighter tolerances and a Python-interpreter arm.

Why a second version (v1 questions and results stay as published):

- v1 has one template per track and 20 questions; v2 has three templates per track, and each question's
  numbers depend only on (seed, track, index), so a larger set extends a smaller one.
- v1's microprice tolerance (0.2%) is wider than the spread, so the bid, the ask and the mid all scored
  as right; v1's bond tolerance (0.5%) could not separate annual from semiannual coupons. v2's tolerances
  separate the conventions each question tests, and booleans are paired with the amount behind them.
- v1 compared tools with no tools only. v2 adds the obvious alternative, a Python interpreter.

Arms, same questions, answer keys, output limit, round limit and ``submit_answer`` tool:

- ``none``: no tools; the answer is a JSON object.
- ``python``: one tool, ``run_python`` (standard library, NumPy, SciPy; sandboxed, see ``sandbox.py``).
- ``mcp``: seven tools of the shipped MCP servers, unmodified, called through an MCP client; every
  result carries the engine's validation status.

Expected values come from the engines the ``mcp`` arm calls, so that arm measures tool choice and
argument passing. ``tests/test_bench_v2.py`` recomputes every expected value from textbook formulas
without the engines, so the ``none`` and ``python`` arms are not scored against an engine's quirk.
"""

from __future__ import annotations

import asyncio
import json
import random
from collections.abc import Callable
from datetime import date
from typing import Any

from fastmcp import Client, FastMCP

from lilavati.bench.datasets import (
    DOC_HASH_AAPL_2024,
    DOC_HASH_CBOE_SPX_2024,
    DOC_HASH_GHG_PROTOCOL_2024,
    DOC_HASH_NASDAQ_ITCH_2024,
    DOC_HASH_US_TREASURY_2024,
    BenchmarkTestCase,
)
from lilavati.bench.sandbox import run_python
from lilavati.core.derivatives import DerivativesEngine
from lilavati.core.execution import ExecutionEngine
from lilavati.core.fixed_income import FixedIncomeEngine
from lilavati.core.sustainability import SustainabilityEngine
from lilavati.mcp_servers.corporate_filings_server import mcp as _filings
from lilavati.mcp_servers.derivatives_server import mcp as _derivatives
from lilavati.mcp_servers.fixed_income_server import mcp as _fixed_income
from lilavati.mcp_servers.portfolio_exec_server import mcp as _execution
from lilavati.mcp_servers.sustainability_server import mcp as _sustainability
from lilavati.schemas.sustainability import SustainabilityLinkedBond

V2_PROMPT_VERSION = "v2.0"
ARMS = ("none", "python", "mcp")
TEMPLATES = 3
Tool = tuple[str, dict[str, Any], Callable[..., Any]]

KEY_DEFS: dict[str, str] = {
    "is_balanced": "bool: total assets equal total liabilities plus total equity",
    "balance_gap": "number: total assets - total liabilities - total equity (0 if balanced)",
    "cash_reconciled": "bool: opening cash plus every cash-flow line equals closing cash",
    "cash_gap": "number: closing cash - opening cash - sum of the cash-flow lines (0 if reconciled)",
    "gross_profit_gap": "number: revenue - cost of revenue - gross profit (0 if consistent)",
    "bond_price": "number: price on a coupon date, per the face value given",
    "modified_duration": "number: modified duration in years, -(1/P) dP/dy with y the quoted annual yield",
    "option_price": "number: Black-Scholes-Merton price of the option described",
    "delta": "number: dPrice/dSpot",
    "gamma": "number: second derivative of the price with respect to spot",
    "vega": "number: price change per 1 percentage-point (0.01) rise in volatility, i.e. dPrice/dSigma / 100",
    "spread": "number: ask price - bid price",
    "microprice": "number: size-weighted mid, (bid*ask_size + ask*bid_size) / (bid_size + ask_size)",
    "order_flow_imbalance": "number: Cont-Kukanov-Stoikov (2014) contribution e_n of the update from the previous "
    "to the current quote, in shares: 1{Pb_n >= Pb_n-1} qb_n - 1{Pb_n <= Pb_n-1} qb_n-1 "
    "- 1{Pa_n <= Pa_n-1} qa_n + 1{Pa_n >= Pa_n-1} qa_n-1 (P price, q size, b bid, a ask)",
    "portfolio_waci": "number: sum of weight * emissions / revenue in USD millions, tCO2e per USD million",
    "slb_target_met": "bool: reported emissions are at or below baseline * (1 - target reduction)",
    "slb_active_coupon": "number: annual coupon rate after any step-up, decimal (0.0425 = 4.25%)",
    "slb_annual_penalty": "number: extra annual interest caused by a step-up, currency units (0 if none)",
}


def _case(track: str, code: str, i: int, title: str, prompt: str, doc: str, data: dict[str, Any],
          expected: dict[str, Any], tol: float) -> BenchmarkTestCase:
    return BenchmarkTestCase(
        case_id=f"{code}-{i % TEMPLATES}-{i:03d}", track=track, title=title, prompt=prompt,
        as_of_date=date(2026, 12, 30), doc_hash=doc, source_citation="generated",
        context_data=data, expected_values=expected, tolerance=tol)


def _t1(rng: random.Random, i: int) -> BenchmarkTestCase:
    kind = i % TEMPLATES
    assets = float(rng.randint(50_000, 500_000))
    liab = float(round(assets * rng.uniform(0.3, 0.8)))
    gap = float(rng.choice([0, 0, rng.randint(50, 3000), -rng.randint(50, 3000)]))
    data = {"total_assets": assets, "total_liabilities": liab, "total_equity": assets - liab - gap}
    expected: dict[str, Any] = {"is_balanced": gap == 0, "balance_gap": gap}
    if kind == 2:
        rev = float(rng.randint(100_000, 700_000))
        cost = float(round(rev * rng.uniform(0.3, 0.8)))
        gp_gap = float(rng.choice([0, 0, rng.randint(50, 3000), -rng.randint(50, 3000)]))
        data |= {"revenue": rev, "cost_of_revenue": cost, "gross_profit": rev - cost - gp_gap}
        expected["gross_profit_gap"] = gp_gap
        prompt = "Check whether the balance sheet balances and whether gross profit agrees with revenue less cost."
    else:
        flows = {"operating_cash_flow": float(rng.randint(50_000, 150_000)),
                 "investing_cash_flow": -float(rng.randint(1_000, 60_000)),
                 "financing_cash_flow": float(rng.choice([-1, -1, 1]) * rng.randint(10_000, 70_000))}
        if kind == 1:
            flows["fx_effect_on_cash"] = float(rng.choice([-1, 1]) * rng.randint(20, 900))
        cash_gap = float(rng.choice([0, 0, rng.randint(50, 2000), -rng.randint(50, 2000)]))
        opening = float(rng.randint(60_000, 90_000))
        data |= {"cash_opening": opening, **flows, "cash_closing": opening + sum(flows.values()) + cash_gap}
        expected |= {"cash_reconciled": cash_gap == 0, "cash_gap": cash_gap}
        prompt = ("Check whether the balance sheet balances and whether the cash flow statement reconciles opening "
                  "to closing cash. Cash-flow lines are signed: outflows are negative.")
    return _case("track1_three_statement", "T1", i, "Statement checks", prompt + " Amounts are in USD millions.",
                 DOC_HASH_AAPL_2024, data, expected, 1e-6)


def _t2(rng: random.Random, i: int) -> BenchmarkTestCase:
    freq = (1, 2, 4)[i % TEMPLATES]
    face, years = float(rng.choice([100, 1000])), float(rng.randint(3, 20))
    coupon, ytm = round(rng.uniform(0.02, 0.09), 4), round(rng.uniform(0.02, 0.10), 4)
    if abs(coupon - ytm) < 0.01:  # near par the coupon frequency hardly moves the price
        ytm = round(coupon + 0.015, 4)
    b = FixedIncomeEngine.analyze_bond(face_value=face, coupon_rate=coupon, ytm=ytm, years_to_maturity=years,
                                       frequency=freq)
    name = {1: "annual", 2: "semiannual", 4: "quarterly"}[freq]
    return _case("track2_fixed_income", "T2", i, "Bond price and duration",
                 f"A fixed-rate bond pays {name} coupons; coupon_rate is the annual rate. The yield is annual, "
                 f"compounded {freq} time(s) a year. Value it on a coupon date (no accrued interest).",
                 DOC_HASH_US_TREASURY_2024,
                 {"face_value": face, "coupon_rate": coupon, "yield_to_maturity": ytm, "maturity_years": years,
                  "coupons_per_year": freq},
                 {"bond_price": b.clean_price, "modified_duration": b.modified_duration}, 1e-4)


def _t5(rng: random.Random, i: int) -> BenchmarkTestCase:
    kind = i % TEMPLATES
    spot = round(rng.uniform(40, 250), 2)
    args: dict[str, float] = {
        "spot": spot, "strike": float(round(spot * rng.uniform(0.85, 1.15))),
        "time_to_maturity": rng.choice([0.25, 0.5, 0.75, 1.0, 1.5, 2.0]),
        "risk_free_rate": round(rng.uniform(0.01, 0.07), 4), "volatility": round(rng.uniform(0.15, 0.5), 3)}
    if kind == 2:
        args["dividend_yield"] = round(rng.uniform(0.01, 0.05), 4)
    is_call = kind != 1
    price = DerivativesEngine.price_european_option(**args, is_call=is_call).price
    g = DerivativesEngine.calculate_bsm_greeks(**args, is_call=is_call)
    data: dict[str, Any] = {"option_type": "call" if is_call else "put", **args}
    dividend = "a continuous dividend yield" if kind == 2 else "no dividends"
    return _case("track5_derivatives", "T5", i, "European option and Greeks",
                 f"Value the European {data['option_type']} under Black-Scholes-Merton with {dividend}. The risk-free "
                 "rate is continuously compounded; time is in years; rates and volatility are decimals.",
                 DOC_HASH_CBOE_SPX_2024, data,
                 {"option_price": price, "delta": g.delta, "gamma": g.gamma, "vega": g.vega}, 1e-3)


def _t6(rng: random.Random, i: int) -> BenchmarkTestCase:
    kind = i % TEMPLATES
    bid_c = rng.randint(2_000, 30_000)
    ask_c = bid_c + rng.choice([2, 3, 5, 10, 25])
    bs, sz = rng.randint(100, 2000), rng.randint(100, 2000)
    if 0.4 < bs / (bs + sz) < 0.6:  # keep the size-weighted mid away from the plain mid
        bs *= 3
    data: dict[str, float] = {"bid_price": bid_c / 100, "bid_size": float(bs), "ask_price": ask_c / 100,
                              "ask_size": float(sz)}
    prev: dict[str, float] = {}
    if kind:
        move = 0 if kind == 1 else rng.choice([-1, 1])  # template 2: both quotes moved one cent
        prev = {"previous_bid_price": (bid_c - move) / 100, "previous_bid_size": float(rng.randint(100, 2000)),
                "previous_ask_price": (ask_c - move) / 100, "previous_ask_size": float(rng.randint(100, 2000))}
    m = ExecutionEngine.analyze_lob_snapshot(
        best_bid=data["bid_price"], best_ask=data["ask_price"], bid_size=data["bid_size"], ask_size=data["ask_size"],
        prev_bid_size=prev.get("previous_bid_size"), prev_ask_size=prev.get("previous_ask_size"),
        prev_best_bid=prev.get("previous_bid_price"), prev_best_ask=prev.get("previous_ask_price"))
    expected = {"spread": m.spread, "microprice": m.micro_price}
    if kind:
        expected["order_flow_imbalance"] = m.order_flow_imbalance
    return _case("track6_microstructure", "T6", i, "Order-book measures",
                 "Compute the requested measures of the current top-of-book quote. Prices are in USD, sizes in shares.",
                 DOC_HASH_NASDAQ_ITCH_2024, {**data, **prev}, expected, 5e-6)


def _t7(rng: random.Random, i: int) -> BenchmarkTestCase:
    kind = i % TEMPLATES
    n = (2, 4, 3)[kind]
    cuts = sorted(rng.sample(range(5, 96), n - 1))
    weights = [(b - a) / 100 for a, b in zip([0, *cuts], [*cuts, 100], strict=True)]
    emissions = [float(rng.randint(20, 900) * 1000) for _ in range(n)]
    revenues = [float(rng.randint(200, 9000)) for _ in range(n)]
    target = rng.choice([0.15, 0.20, 0.25, 0.30])
    baseline = float(rng.randint(100, 900) * 1000)
    # Template 2 reports exactly the target level (met); the others miss or beat it by 1 to 5 points.
    shift = 0 if kind == 2 else rng.choice([-1, 1]) * rng.randint(1, 5)
    reported = float(round(baseline * (100 - round(target * 100) - shift) / 100))
    terms: dict[str, Any] = {"isin": "XS0000000000", "notional": float(rng.randint(50, 900) * 1_000_000),
             "base_coupon_rate": rng.randint(200, 700) / 10_000, "target_reduction_pct": target,
             "baseline_emissions": baseline, "step_up_bps": float(rng.choice([12.5, 25, 37.5, 50])),
             "target_year": 2026}
    slb = SustainabilityEngine.evaluate_slb_covenant(bond=SustainabilityLinkedBond(**terms),
                                                     reported_emissions=reported)
    waci = SustainabilityEngine.calculate_waci(portfolio_weights=weights, emissions=emissions,
                                               revenues_millions=revenues).waci
    return _case("track7_sustainability", "T7", i, "WACI and sustainability-linked bond",
                 "Two separate tasks. (1) Compute the weighted average carbon intensity (WACI) of the portfolio. "
                 "(2) For the sustainability-linked bond, decide whether its emissions target is met and what "
                 "coupon and penalty follow. target_reduction_pct is a fraction; emissions are in tCO2e.",
                 DOC_HASH_GHG_PROTOCOL_2024,
                 {"portfolio": {"weights": weights, "emissions": emissions, "revenues_millions": revenues},
                  "bond": {**terms, "reported_emissions": reported}},
                 {"portfolio_waci": waci, "slb_target_met": slb.spt_achieved,
                  "slb_active_coupon": slb.active_coupon_rate, "slb_annual_penalty": slb.annual_interest_penalty},
                 1e-4)


_BUILDERS = {"T1": _t1, "T2": _t2, "T5": _t5, "T6": _t6, "T7": _t7}


def generate_cases_v2(seed: int, per_track: int) -> list[BenchmarkTestCase]:
    """``per_track`` questions for each of five tracks, interleaved (T1, T2, T5, T6, T7, T1, ...).

    Interleaving keeps a run that stops early balanced across tracks and templates.
    """
    out = []
    for i in range(per_track):
        for code, build in _BUILDERS.items():
            case = build(random.Random(f"lilavati-v2:{seed}:{code}:{i}"), i)
            out.append(case.model_copy(update={"case_id": f"V2-S{seed}-{case.case_id}"}))
    return out


# --- What each arm sees --------------------------------------------------------------------------

_ARM_TEXT = {
    "none": "Work the answer out yourself; you have no tools.",
    "python": "Use the run_python tool for every calculation; do not compute anything yourself.",
    "mcp": "Use the provided finance tools for every calculation; do not compute anything yourself.",
}
SYSTEM_PROMPTS = {
    "none": "You are a quantitative finance analyst.",
    "python": "You are a quantitative finance analyst with a Python interpreter. When done, call submit_answer once "
    "with the requested keys.",
    "mcp": "You are a quantitative finance analyst with deterministic finance tools. When done, call submit_answer "
    "once with the requested keys.",
}


def build_prompt_v2(case: BenchmarkTestCase, arm: str) -> str:
    """The user message. Arms differ only in the tool sentence and in how the answer is handed over."""
    keys = "\n".join(f'  "{k}": {KEY_DEFS[k]}' for k in case.expected_values)
    how = ("Reply with ONLY a JSON object (no prose, no markdown) with exactly these keys:" if arm == "none" else
           "When finished, call the submit_answer tool with exactly these keys:")
    return (f"{_ARM_TEXT[arm]}\n\nTASK: {case.prompt}\n\nINPUT DATA (JSON): {json.dumps(case.context_data)}\n\n"
            f"Give numbers in full precision (at least 8 significant digits); do not round.\n{how}\n{keys}\n")


def submit_schema_v2(case: BenchmarkTestCase) -> dict[str, Any]:
    props = {k: {"type": "boolean" if isinstance(v, bool) else "number", "description": KEY_DEFS[k]}
             for k, v in case.expected_values.items()}
    return {"type": "object", "properties": props, "required": list(props)}


PYTHON_TOOL: dict[str, Tool] = {
    "run_python": (
        "Run a Python 3 script and return what it prints. The standard library, numpy and scipy are available; "
        "there is no network or file access, nothing is kept between calls, and a run is stopped after 20 seconds. "
        "Use print() to see results.",
        {"type": "object", "properties": {"code": {"type": "string", "description": "the script"}},
         "required": ["code"]},
        run_python),
}

# The shipped MCP tools that cover the five tracks: (server, tool name).
MCP_TOOLS: tuple[tuple[FastMCP, str], ...] = (
    (_filings, "diagnose_accounting_identities"), (_fixed_income, "analyze_bond"),
    (_derivatives, "price_european_option"), (_derivatives, "calculate_option_greeks"),
    (_execution, "analyze_order_book_microstructure"), (_sustainability, "calculate_portfolio_carbon_intensity"),
    (_sustainability, "evaluate_sustainability_linked_bond_covenant"),
)


def _mcp_call(server: FastMCP, name: str) -> Callable[..., Any]:
    def call(**kwargs: Any) -> Any:
        async def go() -> Any:
            async with Client(server) as client:
                result = await client.call_tool(name, kwargs)  # raises ToolError on failure
                return result.structured_content
        return asyncio.run(go())
    return call


def mcp_tools() -> dict[str, Tool]:
    """Names, descriptions and schemas exactly as the MCP servers list them, called through an MCP client."""
    async def listing(server: FastMCP) -> dict[str, Any]:
        async with Client(server) as client:
            return {t.name: t for t in await client.list_tools()}
    listings = {id(s): asyncio.run(listing(s)) for s in {id(s): s for s, _ in MCP_TOOLS}.values()}
    out: dict[str, Tool] = {}
    for server, name in MCP_TOOLS:
        t = listings[id(server)][name]
        out[name] = (t.description or "", t.input_schema, _mcp_call(server, name))
    return out


def tools_for(arm: str) -> dict[str, Tool]:
    return {"none": dict, "python": lambda: dict(PYTHON_TOOL), "mcp": mcp_tools}[arm]()
