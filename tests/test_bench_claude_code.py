"""The Claude Code runner of benchmark v2, without calling Claude."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
from fastmcp import Client

from lilavati.bench import claude_code
from lilavati.bench.llm_eval import classify_outcome
from lilavati.bench.v2 import generate_cases_v2, mcp_tools

CASE = generate_cases_v2(2027, 1)[1]
MODEL = "claude-haiku-5-5"


def _events(result: dict[str, Any], served: str = MODEL, tools: list[str] | None = None) -> list[dict[str, Any]]:
    names = [f"mcp__bench__{n}" for n in (*mcp_tools(), "submit_answer")] if tools is None else tools
    return [{"type": "system", "subtype": "init", "tools": names},
            {"type": "assistant", "message": {"id": "a", "model": served}},
            {"type": "rate_limit_event", "rate_limit_info": {"unifiedWindows": {"seven_day": {"utilization": 0.5}}}},
            {"type": "result", "stop_reason": "end_turn", "is_error": False, "result": "",
             "usage": {"input_tokens": 2, "output_tokens": 5, "output_tokens_details": {"thinking_tokens": 3}}, **result}]


def _read(events: list[dict[str, Any]], log: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return claude_code.read_events(events, log or [], CASE, "mcp", MODEL)


def test_server_offers_the_same_tools_as_the_api_runner_and_logs_calls(tmp_path: Path) -> None:
    log = tmp_path / "calls.jsonl"
    server = claude_code.build_server(CASE, "mcp", log)

    async def go() -> tuple[dict[str, Any], str]:
        async with Client(server) as client:
            listed = {t.name: (t.description, t.input_schema) for t in await client.list_tools()}
            d = CASE.context_data
            out = await client.call_tool("analyze_bond", {
                "face_value": d["face_value"], "coupon_rate": d["coupon_rate"], "ytm": d["yield_to_maturity"],
                "years_to_maturity": d["maturity_years"], "frequency": d["coupons_per_year"]})
            await client.call_tool("analyze_bond", {"face_value": -1}, raise_on_error=False)
            return listed, out.content[0].text

    listed, text = asyncio.run(go())
    assert {k: v[:2] for k, v in mcp_tools().items()} == {k: v for k, v in listed.items() if k != "submit_answer"}
    assert "validation" in json.loads(text)
    first, second = (json.loads(line) for line in log.read_text().splitlines())
    assert first["output"] == json.loads(text) and "error" in second


def test_a_submitted_answer_is_read_from_the_log() -> None:
    rec = _read(_events({}), [{"name": "submit_answer", "arguments": CASE.expected_values, "output": {}}])
    assert classify_outcome(rec) == "answered" and rec["parsed"] == CASE.expected_values and rec["n_tool_calls"] == 0
    assert rec["turns"][-1]["usage"]["total_tokens"] == 7 and rec["plan_usage"] == 0.5


@pytest.mark.parametrize(("events", "kind"), [
    (_events({})[:2], "error"),  # stopped at the time limit
    (_events({}, tools=[]), "error"),  # the tools did not load: not the model's failure
    (_events({}, served="another-model"), "error"),
    (_events({"is_error": True, "api_error_status": 429}), "error"),
    (_events({"stop_reason": "refusal", "is_error": True}), "model_error"),
    (_events({}), "model_error"),  # an empty reply
    (_events({"result": "no idea"}), "unparsable"),
])
def test_failures_are_told_apart(events: list[dict[str, Any]], kind: str) -> None:
    assert classify_outcome(_read(events)) == kind


def test_no_api_key_or_user_configuration_reaches_claude_code(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "not-a-real-key")
    assert not {k for k in claude_code.clean_env() if "KEY" in k or "TOKEN" in k}
    cmd = claude_code.command(MODEL, "python", Path("x.json"))
    assert cmd[cmd.index("--setting-sources") + 1] == "" and cmd[cmd.index("--tools") + 1] == ""
