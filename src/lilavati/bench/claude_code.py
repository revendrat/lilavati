"""Answer benchmark v2 questions with Claude through Claude Code (``claude -p``), on the user's own login.

Each question is a new, unsaved Claude Code session with the benchmark's system prompt, no built-in tools and
no user settings, plugins, memory or project files. The arm's tools and ``submit_answer`` come from one local
MCP server (this module run as a script), which logs every call.

What differs from the API runner, and must be said with the results: Claude Code adds a short context of its
own (date, platform, working directory, account email), the same in every arm; tool names carry the prefix
``mcp__bench__``; Claude Code sets the output limit and retries failed requests itself; and reasoning text is
not returned, only its token count. The account email is never stored.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastmcp import FastMCP
from fastmcp.tools import Tool, ToolResult

from lilavati.bench.datasets import BenchmarkTestCase
from lilavati.bench.llm_eval import parse_json
from lilavati.bench.tool_eval import SUBMIT, tool_grounding
from lilavati.bench.v2 import SYSTEM_PROMPTS, build_prompt_v2, submit_schema_v2, tools_for

SERVER = "bench"
TIMEOUT_S = 600
EFFORT = "medium"


class _BenchTool(Tool):
    fn: Callable[..., Any]
    log: Path

    async def run(self, arguments: dict[str, Any]) -> ToolResult:
        entry: dict[str, Any] = {"name": self.name, "arguments": arguments}
        try:
            entry["output"] = await asyncio.to_thread(self.fn, **arguments)
            return ToolResult(content=json.dumps(entry["output"], default=str))
        except Exception as err:
            entry["error"] = f"{type(err).__name__}: {err}"
            raise
        finally:
            with self.log.open("a") as fh:
                fh.write(json.dumps(entry, default=str) + "\n")


def build_server(case: BenchmarkTestCase, arm: str, log: Path) -> FastMCP:
    """The arm's tools, with the names, descriptions and schemas of the API runner, plus ``submit_answer``."""
    server: FastMCP = FastMCP(SERVER)
    tools = {**tools_for(arm), SUBMIT: (
        "Submit the final answer (call once, after all calculations).", submit_schema_v2(case),
        lambda **_: {"status": "answer recorded; reply with the word DONE"})}
    for name, (description, schema, fn) in tools.items():
        server.add_tool(_BenchTool(name=name, description=description, parameters=schema, fn=fn, log=log))
    return server


def command(model: str, arm: str, config: Path) -> list[str]:
    cmd = ["claude", "-p", "--model", model, "--effort", EFFORT, "--system-prompt", SYSTEM_PROMPTS[arm],
           "--tools", "", "--setting-sources", "", "--strict-mcp-config", "--disable-slash-commands",
           "--no-session-persistence", "--output-format", "stream-json", "--verbose"]
    return cmd if arm == "none" else [*cmd, "--mcp-config", str(config), "--allowedTools", f"mcp__{SERVER}"]


def clean_env() -> dict[str, str]:
    """Only what Claude Code needs to find its login: no API keys and nothing from a surrounding session."""
    keep = {k: os.environ[k] for k in ("HOME", "PATH", "USER") if k in os.environ}
    return {**keep, "MCP_CONNECTION_NONBLOCKING": "false", "MCP_TIMEOUT": "60000", "ENABLE_TOOL_SEARCH": "false"}


def version() -> str:
    return subprocess.run(["claude", "--version"], capture_output=True, text=True, env=clean_env(),
                          check=True).stdout.strip()


def read_events(events: list[dict[str, Any]], log: list[dict[str, Any]], case: BenchmarkTestCase, arm: str,
                model: str) -> dict[str, Any]:
    """The fields of a result record from Claude Code's event stream and the tool server's log."""
    init = next((e for e in events if e.get("subtype") == "init"), {})
    result = next((e for e in events if e.get("type") == "result"), None)
    expected = set() if arm == "none" else {f"mcp__{SERVER}__{n}" for n in (*tools_for(arm), SUBMIT)}
    messages: dict[str, dict[str, Any]] = {}
    for e in events:
        if e.get("type") == "assistant":
            m = e["message"]
            messages.setdefault(m["id"], {"finish_reason": None, "usage": None, "served_model": m["model"],
                                          "reasoning": None})
    turns = list(messages.values())
    submitted = [c["arguments"] for c in log if c["name"] == SUBMIT and "output" in c]
    calls = [c for c in log if c["name"] != SUBMIT]
    finish = message = parsed = None
    if result is None:
        raw = "__ERROR__ Timeout"
    elif set(init.get("tools", [])) != expected:
        raw, message = "__ERROR__ ToolsNotLoaded", f"tools: {init.get('tools')}"
    elif result.get("stop_reason") == "refusal":
        raw, finish = "__MODEL_ERROR__ refusal", "refusal"
    elif result.get("is_error"):
        raw, message = f"__ERROR__ HTTP {result.get('api_error_status')}", str(result.get("result"))[:300]
    elif {t["served_model"] for t in turns} != {model}:
        raw, message = "__ERROR__ OtherModel", f"answered by {sorted({t['served_model'] for t in turns})}"
    else:
        finish, raw = result.get("stop_reason"), str(result.get("result") or "")
        if submitted:
            parsed, raw = submitted[-1], raw if raw.strip() else json.dumps(submitted[-1])
        else:
            parsed = parse_json(raw)
            raw = raw if raw.strip() else "__MODEL_ERROR__ empty_reply"
    if result is not None and turns:  # Claude Code reports token use for the whole session
        u = result.get("usage") or {}
        usage = {k: u.get(k, 0) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens",
                                          "output_tokens")}
        turns[-1] |= {"finish_reason": finish, "usage": {
            **usage, "total_tokens": sum(usage.values()),
            "thinking_tokens": (u.get("output_tokens_details") or {}).get("thinking_tokens", 0),
            "list_price_usd": result.get("total_cost_usd")}}
    grounded, numeric = tool_grounding(case, parsed, [c["output"] for c in calls if "output" in c])
    return {"raw": raw, "finish_reason": finish, "parsed": parsed, "submitted": bool(submitted), "late_error": None,
            "rejected_output": None, "tool_calls": calls, "n_tool_calls": len(calls), "grounded_fields": grounded,
            "numeric_fields": numeric, "turns": turns, "provider_message": message,
            "plan_usage": plan_usage(events)}


def plan_usage(events: list[dict[str, Any]]) -> float | None:
    """The fullest of the login's usage windows (0 to 1), as Claude Code last reported it."""
    used = [w["utilization"] for e in events if e.get("type") == "rate_limit_event"
            for w in (e["rate_limit_info"].get("unifiedWindows") or {}).values() if "utilization" in w]
    return max(used, default=None)


def ask(case: BenchmarkTestCase, arm: str, model: str) -> dict[str, Any]:
    """Answer one question in a new Claude Code session."""
    work = Path(tempfile.mkdtemp(prefix="bench-"))
    try:
        (cwd := work / "work").mkdir()
        log, config = work / "calls.jsonl", work / "mcp.json"
        (work / "case.json").write_text(case.model_dump_json())
        config.write_text(json.dumps({"mcpServers": {SERVER: {
            "command": sys.executable, "args": ["-m", "lilavati.bench.claude_code", str(work / "case.json"), arm,
                                                str(log)]}}}))
        try:
            out = subprocess.run(command(model, arm, config), input=build_prompt_v2(case, arm), text=True,
                                 capture_output=True, timeout=TIMEOUT_S, cwd=cwd, env=clean_env(), check=False).stdout
        except subprocess.TimeoutExpired:
            out = ""
        events = [json.loads(line) for line in out.splitlines() if line.startswith("{")]
        calls = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
        return read_events(events, calls, case, arm, model)
    finally:
        shutil.rmtree(work)


if __name__ == "__main__":
    build_server(BenchmarkTestCase.model_validate_json(Path(sys.argv[1]).read_text()), sys.argv[2],
                 Path(sys.argv[3])).run(show_banner=False)
