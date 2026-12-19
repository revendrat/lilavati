"""The answer reviewer (`lilavati.bench.review`).

There is no published reference for reviewing an answer, so the reviewer is tested two ways:
- planted faults: hand-built records whose fault class is known by construction (a sign flipped in one
  tool argument, a wrong coupon frequency, a tool output changed before submitting, ...), each checked
  for the class *and* the reason, plus correct replies that must give no finding;
- the stored replies in results/: the faults it reports agree with the scores computed at run time, and
  it finds the cash-flow sign misreads that the QRD paper reports for Qwen3.8 27B from the same records.
The correct values come from the tools the tool arm offers, which call reference-checked engines
(docs/validation/).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from lilavati.bench.analysis import load_records
from lilavati.bench.datasets import BenchmarkTestCase, case_content_hash, load_all_test_cases
from lilavati.bench.generator import generate_cases
from lilavati.bench.llm_eval import case_index
from lilavati.bench.review import ReviewReport, review_record, review_results
from lilavati.bench.tool_eval import TOOLS

CASES = {c.case_id: c for c in generate_cases(2026, 4)}
T1_BALANCED_RECONCILES = CASES["GEN-S2026-N4-T1-000"]  # balances; cash reconciles
T1_UNBALANCED = CASES["GEN-S2026-N4-T1-001"]  # does not balance; cash reconciles
BOND = CASES["GEN-S2026-N4-T2-000"]  # 6-year annual bond, coupon 2.15%, yield 6.98%


def call(name: str, **arguments: Any) -> dict[str, Any]:
    """A tool call as the tool arm records it."""
    return {"name": name, "arguments": arguments, "output": TOOLS[name][2](**arguments)}


def record(case: BenchmarkTestCase, parsed: dict[str, Any] | None, calls: list[dict[str, Any]] | None = None,
           raw: str | None = None, **extra: Any) -> dict[str, Any]:
    return {"model": "planted", "case": case.case_id, "case_hash": case_content_hash(case),
            "raw": raw if raw is not None else "{}", "finish_reason": "stop", "parsed": parsed,
            "arm": "tools" if calls is not None else "no_tools", "tool_calls": calls or [], **extra}


def t1_calls(case: BenchmarkTestCase, **override: float) -> list[dict[str, Any]]:
    ctx = {**case.context_data, **override}
    return [call("verify_balance_sheet", total_assets=ctx["total_assets"],
                 total_liabilities=ctx["total_liabilities"], shareholders_equity=ctx["total_equity"]),
            call("reconcile_cash_flow", cash_start=ctx["cash_start"], cfo=ctx["cfo"], cfi=ctx["cfi"],
                 cff=ctx["cff"], cash_end=ctx["cash_end"])]


def bond_call(case: BenchmarkTestCase = BOND, **override: Any) -> dict[str, Any]:
    ctx = case.context_data
    args = {"face_value": ctx["face_value"], "coupon_rate": ctx["coupon_rate"], "ytm": ctx["ytm"],
            "years_to_maturity": ctx["maturity_years"], "frequency": 1, **override}
    return call("price_bond", **args)


def kinds(report: ReviewReport) -> list[str]:
    return [f.kind for f in report.findings]


# --- correct replies: no finding ---------------------------------------------------------------

def test_correct_replies_have_no_findings() -> None:
    t1 = dict(T1_UNBALANCED.expected_values)
    assert review_record(T1_UNBALANCED, record(T1_UNBALANCED, t1)).findings == []
    assert review_record(T1_UNBALANCED, record(T1_UNBALANCED, t1, t1_calls(T1_UNBALANCED))).findings == []
    price = bond_call()["output"]["clean_price"]
    report = review_record(BOND, record(BOND, {"bond_price": price}, [bond_call()]))
    assert report.findings == [] and report.verdict == "no faults found"
    # The corrected analysis is the tool call with the case's inputs, and its answer is the case's key.
    assert report.working[0].arguments == {"face_value": 100.0, "coupon_rate": 0.0215, "ytm": 0.0698,
                                           "years_to_maturity": 6.0, "frequency": 1}
    assert report.corrected == {"bond_price": BOND.expected_values["bond_price"]}


# --- planted faults ----------------------------------------------------------------------------

def test_sign_flipped_cash_outflow_is_a_misread_input() -> None:
    case = T1_BALANCED_RECONCILES
    cfi = case.context_data["cfi"]
    assert cfi < 0  # an outflow
    calls = t1_calls(case, cfi=-cfi)  # passed as a positive number
    assert calls[1]["output"]["reconciles"] is False
    answer = {**case.expected_values, "cash_reconciled": False}  # what its own tool said
    report = review_record(case, record(case, answer, calls))
    misread = [f for f in report.findings if f.kind == "misread_input"]
    assert [(f.key, f.observed, f.expected) for f in misread] == [("reconcile_cash_flow.cfi", -cfi, cfi)]
    assert "sign flipped" in misread[0].detail
    wrong = [f for f in report.findings if f.kind == "wrong_value"]
    assert [(f.key, f.observed, f.expected) for f in wrong] == [("cash_reconciled", False, True)]
    assert "changed_after_tool" not in kinds(report)  # it copied its tool faithfully: the input was the fault


def test_percent_passed_as_decimal_is_named() -> None:
    report = review_record(BOND, record(BOND, {"bond_price": 1.0}, [bond_call(coupon_rate=2.15)]))
    misread = [f for f in report.findings if f.kind == "misread_input"]
    assert len(misread) == 1 and misread[0].key == "price_bond.coupon_rate"
    assert "100 times the input" in misread[0].detail


def bond_case(coupon_rate: float, ytm: float, maturity_years: float) -> BenchmarkTestCase:
    """BOND with other terms; the expected price is the tool's, so the answer-key check passes."""
    ctx = {**BOND.context_data, "coupon_rate": coupon_rate, "ytm": ytm, "maturity_years": maturity_years}
    case = BOND.model_copy(update={"context_data": ctx})
    price = bond_call(case)["output"]["clean_price"]
    return case.model_copy(update={"expected_values": {"bond_price": price}})


def test_misread_hidden_by_the_tolerance_is_still_reported() -> None:
    # For this bond semiannual coupons move the price by 0.41%, inside the case's 0.5% tolerance: the
    # answer scores as right, but the input was misread, and the review says so.
    semi = bond_call(frequency=2)
    price = semi["output"]["clean_price"]
    assert abs(price / BOND.expected_values["bond_price"] - 1) < BOND.tolerance
    report = review_record(BOND, record(BOND, {"bond_price": price}, [semi]))
    assert kinds(report) == ["misread_input"] and report.faults[0].key == "price_bond.frequency"


def test_wrong_frequency_is_a_misread_and_the_probe_names_it() -> None:
    case = bond_case(coupon_rate=0.02, ytm=0.12, maturity_years=20.0)  # far from par: frequency matters
    semi = bond_call(case, frequency=2)
    price = semi["output"]["clean_price"]
    assert abs(price / case.expected_values["bond_price"] - 1) > case.tolerance
    report = review_record(case, record(case, {"bond_price": price}, [semi]))
    assert [f.key for f in report.findings if f.kind == "misread_input"] == ["price_bond.frequency"]
    assert sorted(f.kind for f in report.faults) == ["misread_input", "wrong_value"]
    probes = [f.detail for f in report.findings if f.kind == "consistent_with"]
    assert len(probes) == 1 and "semiannual" in probes[0] and "not that the model made it" in probes[0]


def test_answer_changed_after_the_tool() -> None:
    price = bond_call()["output"]["clean_price"]
    report = review_record(BOND, record(BOND, {"bond_price": price + 1.0}, [bond_call()]))
    assert sorted(kinds(report)) == ["changed_after_tool", "wrong_value"]
    changed = next(f for f in report.findings if f.kind == "changed_after_tool")
    assert changed.observed == price + 1.0 and changed.expected == price


def test_boolean_contradicting_the_models_own_tool() -> None:
    case = T1_UNBALANCED
    answer = {**case.expected_values, "is_balanced": True}  # its own tool said False
    report = review_record(case, record(case, answer, t1_calls(case)))
    assert sorted(kinds(report)) == ["changed_after_tool", "wrong_value"]


def test_fewer_digits_within_tolerance_is_a_note_not_a_fault() -> None:
    price = bond_call()["output"]["clean_price"]
    report = review_record(BOND, record(BOND, {"bond_price": round(price, 4)}, [bond_call()]))
    assert kinds(report) == ["transcription"] and report.faults == []


def test_missing_key_and_no_answer() -> None:
    case = T1_UNBALANCED
    partial = {k: v for k, v in case.expected_values.items() if k != "cash_reconciled"}
    assert kinds(review_record(case, record(case, partial))) == ["missing_key"]
    stopped = record(case, None, t1_calls(case), raw="__MODEL_ERROR__ tool_round_limit")
    report = review_record(case, stopped)
    assert kinds(report) == ["no_answer"] and "model_error" in report.findings[0].detail


def test_repeated_identical_calls_are_a_note() -> None:
    case = T1_UNBALANCED
    calls = t1_calls(case) + t1_calls(case)[1:] * 2
    report = review_record(case, record(case, dict(case.expected_values), calls))
    assert kinds(report) == ["repeated_call"] and report.findings[0].observed == 3 and report.faults == []


def test_probe_one_year_short_and_par() -> None:
    short = bond_call(years_to_maturity=5.0)["output"]["clean_price"]
    report = review_record(BOND, record(BOND, {"bond_price": short}))
    assert [f.detail.split(" if ")[1].split(" (")[0] for f in report.findings if f.kind == "consistent_with"] == [
        "the maturity were one year shorter"]
    par = review_record(BOND, record(BOND, {"bond_price": 100.0}))
    assert any("par price" in f.detail for f in par.findings if f.kind == "consistent_with")


def test_probe_within_tolerance_of_the_right_answer_is_not_offered() -> None:
    # A bond close to par (5% coupon, 5.05% yield, 5 years): every named misreading prices it within the
    # 0.5% tolerance of the right price, so none can be told apart from the right answer. An answer 0.4%
    # above par is wrong (about 0.6% off) and within tolerance of the par price, but the review must not
    # offer "a par price" (or any other misreading) as an explanation.
    case = bond_case(coupon_rate=0.05, ytm=0.0505, maturity_years=5.0)
    right = case.expected_values["bond_price"]
    answer = 100.0 * 1.004
    assert abs(answer / right - 1) > case.tolerance > abs(answer / 100.0 - 1)
    report = review_record(case, record(case, {"bond_price": answer}))
    assert kinds(report) == ["wrong_value"]


def test_keys_without_a_rule_are_listed_not_passed() -> None:
    golden = next(c for c in load_all_test_cases() if c.case_id == "LILAVATI-T2-001")
    report = review_record(golden, record(golden, {}))
    assert report.not_reviewed == ["merton_distance_to_default_positive", "default_probability_in_range"]
    assert "Not reviewed" in report.to_text()


def test_refuses_unsupported_track_other_question_and_bad_key() -> None:
    option = next(c for c in CASES.values() if c.track == "track5_derivatives")
    with pytest.raises(ValueError, match="not covered"):
        review_record(option, record(option, {}))
    with pytest.raises(ValueError, match="different question"):
        review_record(BOND, {**record(BOND, {}), "case_hash": "0" * 64})
    bad_key = BOND.model_copy(update={"expected_values": {"bond_price": 80.0}})
    with pytest.raises(ValueError, match="check the answer key"):
        review_record(bad_key, record(bad_key, {"bond_price": 80.0}))


# --- the stored replies ------------------------------------------------------------------------

REPORTS = review_results("results")
ANSWER_FAULTS = {"no_answer", "missing_key", "wrong_value"}


def test_stored_replies_faults_agree_with_the_run_time_scores() -> None:
    scores: dict[tuple[str | None, str, str], float] = {}
    for entry in json.loads(Path("results/manifest.json").read_text())["files"]:
        if entry.get("status") == "current" and entry.get("case_set") == "generated":
            for r in load_records(entry["path"]):
                case = case_index(generate_cases(entry["seed"], entry["per_track"]))[r["case"]]  # old ids too
                scores[(r["model"], r.get("arm", entry.get("arm", "no_tools")), case.case_id)] = r["score"]
    assert len(REPORTS) == 92
    for rep in REPORTS:
        has_answer_fault = any(f.kind in ANSWER_FAULTS for f in rep.findings)
        assert has_answer_fault == (scores[(rep.model, rep.arm, rep.case_id)] < 1), rep.case_id


def test_stored_qwen38_tool_runs_passed_cash_outflows_as_positive() -> None:
    qwen = [r for r in REPORTS if r.model == "qwen/qwen3.8-27b" and r.arm == "tools" and r.track == "track1_three_statement"]
    assert len(qwen) == 4
    for rep in qwen:
        misread = sorted((f.key or "", "sign flipped" in f.detail) for f in rep.findings if f.kind == "misread_input")
        assert misread == [("reconcile_cash_flow.cff", True), ("reconcile_cash_flow.cfi", True)], rep.case_id
        assert "no_answer" in kinds(rep) and "repeated_call" in kinds(rep)
        assert rep.corrected["cash_reconciled"] is CASES[rep.case_id].expected_values["cash_reconciled"]
