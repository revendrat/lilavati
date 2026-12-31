"""Benchmark v2: expected values against textbook formulas, the sandbox, and the three arms with a mocked model."""

from __future__ import annotations

import importlib.util
import json
import math
import shutil
from pathlib import Path
from statistics import NormalDist
from typing import Any

import httpx
import pytest

from lilavati.bench.llm_eval import classify_outcome
from lilavati.bench.runner import BenchmarkRunner
from lilavati.bench.sandbox import run_python
from lilavati.bench.v2 import KEY_DEFS, build_prompt_v2, generate_cases_v2, mcp_tools
from lilavati.llm.providers import ModelProvider, ModelSpec

CASES = generate_cases_v2(2027, 30)
SPEC = ModelSpec(provider=ModelProvider.OPENAI, model_name="m", base_url="https://example.test/v1", max_retries=0,
                 extra_body={"reasoning_effort": "medium"})
needs_sandbox = pytest.mark.skipif(shutil.which("sandbox-exec") is None, reason="macOS sandbox-exec only")


def _script(name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, Path("scripts") / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def reference(track: str, d: dict[str, Any]) -> dict[str, Any]:
    """Every answer from the definition in KEY_DEFS, with the standard library only."""
    if track == "track1_three_statement":
        gap = d["total_assets"] - d["total_liabilities"] - d["total_equity"]
        out: dict[str, Any] = {"is_balanced": gap == 0, "balance_gap": gap}
        if "revenue" in d:
            return {**out, "gross_profit_gap": d["revenue"] - d["cost_of_revenue"] - d["gross_profit"]}
        flows = sum(v for k, v in d.items() if k.endswith("cash_flow") or k.startswith("fx"))
        cash = d["cash_closing"] - d["cash_opening"] - flows
        return {**out, "cash_reconciled": cash == 0, "cash_gap": cash}
    if track == "track2_fixed_income":
        f, y = d["coupons_per_year"], d["yield_to_maturity"]
        n = round(d["maturity_years"] * f)
        flows_t = [(k, d["face_value"] * (d["coupon_rate"] / f + (k == n))) for k in range(1, n + 1)]
        price = sum(c / (1 + y / f) ** k for k, c in flows_t)
        slope = sum(-k / f * c / (1 + y / f) ** (k + 1) for k, c in flows_t)
        return {"bond_price": price, "modified_duration": -slope / price}
    if track == "track5_derivatives":
        s, k, t, r, v = (d[x] for x in ("spot", "strike", "time_to_maturity", "risk_free_rate", "volatility"))
        q, nd = d.get("dividend_yield", 0.0), NormalDist()
        w = 1 if d["option_type"] == "call" else -1
        d1 = (math.log(s / k) + (r - q + v * v / 2) * t) / (v * math.sqrt(t))
        d2 = d1 - v * math.sqrt(t)
        dq = math.exp(-q * t)
        return {"option_price": w * (s * dq * nd.cdf(w * d1) - k * math.exp(-r * t) * nd.cdf(w * d2)),
                "delta": w * dq * nd.cdf(w * d1), "gamma": dq * nd.pdf(d1) / (s * v * math.sqrt(t)),
                "vega": s * dq * nd.pdf(d1) * math.sqrt(t) / 100}
    if track == "track6_microstructure":
        b, a, qb, qa = d["bid_price"], d["ask_price"], d["bid_size"], d["ask_size"]
        out = {"spread": a - b, "microprice": (b * qa + a * qb) / (qb + qa)}
        if "previous_bid_price" in d:
            pb, pa = d["previous_bid_price"], d["previous_ask_price"]
            out["order_flow_imbalance"] = ((b >= pb) * qb - (b <= pb) * d["previous_bid_size"]
                                           - (a <= pa) * qa + (a >= pa) * d["previous_ask_size"])
        return out
    p, bond = d["portfolio"], d["bond"]
    met = bond["reported_emissions"] <= bond["baseline_emissions"] * (1 - bond["target_reduction_pct"]) * (1 + 1e-12)
    step = 0.0 if met else bond["step_up_bps"] / 1e4
    return {"portfolio_waci": sum(w * e / r for w, e, r in zip(*p.values(), strict=True)), "slb_target_met": met,
            "slb_active_coupon": bond["base_coupon_rate"] + step, "slb_annual_penalty": bond["notional"] * step}


def score(case: Any, answer: dict[str, Any]) -> float:
    return BenchmarkRunner([case])._score_case_accuracy(case, answer)


def test_expected_values_match_the_definitions_without_the_engines() -> None:
    for c in CASES:
        ref = reference(c.track, c.context_data)
        assert set(ref) == set(c.expected_values) <= set(KEY_DEFS)
        for k, v in c.expected_values.items():
            assert ref[k] == v if isinstance(v, bool) else math.isclose(ref[k], v, rel_tol=1e-9, abs_tol=1e-9), (c.case_id, k)
        assert score(c, ref) == 1.0


def test_tolerances_separate_the_conventions_tested() -> None:
    for c in CASES:
        d = c.context_data
        if c.track == "track6_microstructure":  # v1 scored the bid, the ask and the mid as the microprice
            for wrong in (d["bid_price"], d["ask_price"], (d["bid_price"] + d["ask_price"]) / 2):
                assert not math.isclose(wrong, c.expected_values["microprice"], rel_tol=c.tolerance), c.case_id
        if c.track == "track2_fixed_income":
            for f in {1, 2, 4} - {d["coupons_per_year"]}:
                wrong = reference(c.track, {**d, "coupons_per_year": f})["bond_price"]
                assert not math.isclose(wrong, c.expected_values["bond_price"], rel_tol=c.tolerance), c.case_id


def test_a_content_free_answer_scores_low() -> None:
    for guess in (True, False):
        scores = [score(c, {k: guess if isinstance(v, bool) else 0.0 for k, v in c.expected_values.items()}) for c in CASES]
        assert sum(scores) / len(scores) < 0.25


def test_a_larger_set_extends_a_smaller_one() -> None:
    small = generate_cases_v2(2027, 5)
    assert [c.context_data for c in small] == [c.context_data for c in CASES[:25]]
    assert len({json.dumps(c.context_data) for c in CASES}) == len(CASES) == 150


@needs_sandbox
@pytest.mark.parametrize("code", [
    "import lilavati", "import os; print(os.listdir('/Users'))", "open('/tmp/lilavati_sandbox', 'w')",
    "import socket; socket.create_connection(('127.0.0.1', 9), 1)", "import os; os.fork()",
    "import subprocess; subprocess.run(['/bin/ls'])"])
def test_the_sandbox_blocks(code: str) -> None:
    out = run_python(code)
    assert out["exit_code"] != 0
    assert "Operation not permitted" in out["stderr"] or "No module named 'lilavati'" in out["stderr"]


@needs_sandbox
def test_the_sandbox_computes_and_hides_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "not-a-real-key")
    out = run_python("import os, numpy, scipy.stats as s\nprint(s.norm.cdf(0.0), 'GROQ_API_KEY' in os.environ)")
    assert out["stdout"].strip() == "0.5 False", out["stderr"]


@needs_sandbox
def test_packages_outside_the_sandbox_look_absent() -> None:
    # z3 is always installed; NumPy skips an optional package only if its import says "not found"
    out = run_python("import numpy.f2py\ntry:\n    import z3\nexcept ModuleNotFoundError as e:\n    print(e)")
    assert out["stdout"].strip() == "No module named 'z3'", out["stderr"]


def _reply(message: dict[str, Any], finish: str) -> dict[str, Any]:
    return {"model": "m", "usage": {"total_tokens": 10},
            "choices": [{"finish_reason": finish, "message": {"role": "assistant", "reasoning": "because", **message}}]}


def _call(name: str, args: Any) -> dict[str, Any]:
    text = args if isinstance(args, str) else json.dumps(args)
    return _reply({"content": None, "tool_calls": [{"id": "c", "type": "function",
                                                    "function": {"name": name, "arguments": text}}]}, "tool_calls")


def _run(case: Any, arm: str, replies: list[dict[str, Any]]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    sent: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, json=replies[len(sent) - 1])

    return _script("run_benchmark_v2").answer(case, arm, SPEC, 8, httpx.MockTransport(handler)), sent


def test_mcp_arm_returns_the_validation_status_to_the_model() -> None:
    case = CASES[1]
    d = case.context_data
    args = {"face_value": d["face_value"], "coupon_rate": d["coupon_rate"], "ytm": d["yield_to_maturity"],
            "years_to_maturity": d["maturity_years"], "frequency": d["coupons_per_year"]}
    rec, sent = _run(case, "mcp", [_call("analyze_bond", args), _call("submit_answer", case.expected_values),
                                   _reply({"content": "DONE"}, "stop")])
    assert rec["score"] == 1.0 and rec["grounded_fields"] == rec["numeric_fields"] == 2
    assert {t["function"]["name"] for t in sent[0]["tools"]} == {*mcp_tools(), "submit_answer"}
    assert '"validation"' in sent[1]["messages"][-1]["content"]
    assert sent[0]["reasoning_effort"] == "medium" and rec["turns"][0]["reasoning"] == "because"


@needs_sandbox
def test_python_arm_runs_the_models_code() -> None:
    case = CASES[3]
    rec, sent = _run(case, "python", [_call("run_python", {"code": "print(6 * 7)"}),
                                      _call("submit_answer", case.expected_values), _reply({"content": "DONE"}, "stop")])
    assert '"stdout": "42\\n"' in sent[1]["messages"][-1]["content"] and rec["score"] == 1.0


def test_arm_without_tools_sends_none_and_reads_the_reply() -> None:
    rec, sent = _run(CASES[0], "none", [_reply({"content": json.dumps(CASES[0].expected_values)}, "stop")])
    assert "tools" not in sent[0] and rec["score"] == 1.0


def test_malformed_arguments_are_the_models_failure_and_are_kept() -> None:
    rec, _ = _run(CASES[1], "mcp", [_call("analyze_bond", '{"face_value": 100,')])
    assert classify_outcome(rec) == "model_error" and "face_value" in rec["rejected_output"]


def test_prompts_differ_only_in_the_tool_and_answer_sentences() -> None:
    texts = [build_prompt_v2(CASES[0], arm).splitlines() for arm in ("none", "python", "mcp")]
    changed = [i for i, lines in enumerate(zip(*texts, strict=True)) if len(set(lines)) > 1]
    assert len(changed) == 2


def test_statistics_recover_a_planted_difference() -> None:
    stats = _script("benchmark_v2_statistics")
    rows = [{"model": m, "sample": 0, "case": c.case_id, "track": c.track, "arm": a, "outcome": "answered",
             "score": s, "all_right": float(s == 1), "turns": []}
            for m in ("x", "y") for c in CASES for a, s in (("mcp", 1.0), ("python", 0.75), ("none", 0.5))]
    out = stats.analyse(rows)["comparisons"]
    assert out["mcp - python"]["pooled"]["mean_diff"] == 0.25 and out["mcp - none"]["pooled"]["questions"] == 150
    rows[0]["outcome"] = "error"  # a provider error removes its pair, it is not a zero
    assert stats.analyse(rows)["comparisons"]["mcp - python"]["pooled"]["pairs"] == 299


def test_tracing_flags_what_no_tool_returned() -> None:
    stats = _script("benchmark_v2_statistics")
    out = {"stdout": "price=np.float64(1,234.5678) z = -1.5e-3", "stderr": "", "exit_code": 0}
    row = {"case": "q", "outcome": "answered", "tool_calls": [{"output": out}]}
    fields = {"q": ["a", "b"]}

    def result(a: Any, b: Any, score: float) -> dict[str, int]:
        found = stats.tracing([{**row, "parsed": {"a": a, "b": b}, "score": score}], fields)
        return {k: v for k, v in found.items() if v and k not in ("questions", "numeric_fields")}

    assert result(1234.5678, -0.0015, 1.0) == {}
    assert result("PLACEHOLDER", -0.0015, 0.5) == {"fields_not_traced": 1, "flagged_and_wrong": 1}
    assert result(1243.5678, -0.0015, 0.5) == {"fields_not_traced": 1, "flagged_and_wrong": 1}  # digits swapped
    assert result(1234.5678, None, 0.5) == {"fields_not_traced": 1, "flagged_and_wrong": 1}
    assert result(1234.5678, 0.0015, 1.0) == {"fields_not_traced": 1, "flagged_but_right": 1}  # sign lost
    assert result(-0.0015, 1234.5678, 0.0) == {"wrong_but_not_flagged": 1}  # swapped fields pass: origin, not truth
    assert stats.returned_numbers({"price": 2.0, "validation": {"open_items": "five of 7"}}) == [2.0]


def test_misses_give_the_size_of_each_error() -> None:
    stats = _script("benchmark_v2_statistics")
    case = next(c for c in CASES if "modified_duration" in c.expected_values)
    key = case.expected_values

    def result(**changed: Any) -> dict[str, Any]:
        row = {"case": case.case_id, "outcome": "answered", "score": 0.5, "parsed": {**key, **changed}}
        return stats.misses([row], {case.case_id: case})

    near = result(modified_duration=key["modified_duration"] * 1.0005)
    assert near["every_error_within_0.1_per_cent"] == 1
    assert near["by_question"][case.case_id] == {"modified_duration": 0.0005}
    far = result(modified_duration=key["modified_duration"] * 0.9)
    assert far["every_error_within_0.1_per_cent"] == 0 and far["wrong_fields"] == {"modified_duration": 1}
    text = result(modified_duration="PLACEHOLDER")  # no relative error, so never a near miss
    assert text["by_question"][case.case_id] == {"modified_duration": None}
    assert text["every_error_within_0.1_per_cent"] == 0


def test_misses_agree_with_the_stored_scores() -> None:
    """The fields named as wrong are exactly those the stored score took off."""
    stats = _script("benchmark_v2_statistics")
    cases = {c.case_id: c for c in CASES}
    rows = [r for r in stats.load() if r["arm"] == "none"]
    found = stats.misses(rows, cases)["by_question"]
    assert set(found) == {r["case"] for r in rows if r["score"] < 1.0}
    for r in rows:
        if r["case"] in found:
            n = len(cases[r["case"]].expected_values)
            assert r["score"] == pytest.approx(1 - len(found[r["case"]]) / n, abs=1e-3)


CLAUDE_SPEC = ModelSpec(provider=ModelProvider.ANTHROPIC, model_name="claude-opus-5-6", temperature=None,
                        max_retries=0, extra_body={"output_config": {"effort": "medium"}})


def _run_claude(case: Any, arm: str, replies: list[tuple[str, list[dict[str, Any]]]],
                ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    sent: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        stop, content = replies[len(sent) - 1]
        return httpx.Response(200, json={"model": "claude-opus-5-6", "stop_reason": stop, "content": content,
                                         "usage": {"input_tokens": 7, "output_tokens": 3}})

    return _script("run_benchmark_v2").answer(case, arm, CLAUDE_SPEC, 8, httpx.MockTransport(handler)), sent


def test_claude_gets_its_thinking_back_and_no_temperature() -> None:
    case = CASES[1]
    first = [{"type": "thinking", "thinking": "because", "signature": "s"},
             {"type": "tool_use", "id": "t", "name": "submit_answer", "input": case.expected_values}]
    rec, sent = _run_claude(case, "mcp", [("tool_use", first), ("end_turn", [])])
    assert "temperature" not in sent[0] and sent[0]["output_config"] == {"effort": "medium"}
    assert sent[1]["messages"][:1] == sent[0]["messages"] and sent[1]["messages"][1]["content"] == first
    assert rec["turns"][0]["reasoning"] == "because" and rec["turns"][0]["usage"]["total_tokens"] == 10
    # Nothing to add after submitting is an answer, not a provider error to ask again.
    assert classify_outcome(rec) == "answered" and rec["score"] == 1.0


def test_claude_failures_are_results_and_cut_off_calls_do_not_run() -> None:
    case = CASES[1]
    call = [{"type": "tool_use", "id": "t", "name": "submit_answer", "input": {}}]
    for stop, content, kind in (("refusal", [], "model_error"), ("end_turn", [], "model_error"),
                                ("max_tokens", call, "truncated")):
        rec, sent = _run_claude(case, "mcp", [(stop, content)])
        assert classify_outcome(rec) == kind and rec["n_tool_calls"] == 0 and not rec["submitted"] and len(sent) == 1
