"""Run Līlāvatī-Bench v2 (``lilavati.bench.v2``): the arms none, python and mcp on the same questions.

One file per model holds every arm. Records are appended as they finish and questions are interleaved over
arms and tracks, so a run stopped by a rate limit is balanced and continues where it stopped (run the same
command again). Only provider errors are asked again; a model's own failure is a result. After five provider
errors in a row the run stops. Reasoning settings are sent explicitly and stored with each run, and every
turn's token use and reasoning text is kept.

The key is read only from ANTHROPIC_API_KEY (Claude) or GROQ_API_KEY and is never written, logged or passed to model-written code.

    uv run python scripts/run_benchmark_v2.py --model claude-opus-5-6 --per-track 1 --pilot   # connection test
    uv run python scripts/run_benchmark_v2.py --model claude-opus-5-6

With ``--claude-code`` a Claude model is asked through Claude Code on this machine's Claude login, with no API
key (``lilavati.bench.claude_code`` says what differs). The run stops when the plan's usage window reaches
``--stop-at-usage``.

    uv run python scripts/run_benchmark_v2.py --model claude-opus-5-6 --claude-code

Claude models accept no temperature, so none is sent, and always reason. A refused request is that model's
result: the API's option to answer with another model is not used.
"""

from __future__ import annotations

import argparse
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import httpx

from lilavati.bench import claude_code
from lilavati.bench.datasets import BenchmarkTestCase, case_content_hash
from lilavati.bench.llm_eval import PROVIDERS, classify_outcome, run_metadata
from lilavati.bench.runner import BenchmarkRunner
from lilavati.bench.tool_eval import run_case
from lilavati.bench.v2 import (
    ARMS,
    SYSTEM_PROMPTS,
    V2_PROMPT_VERSION,
    build_prompt_v2,
    generate_cases_v2,
    submit_schema_v2,
    tools_for,
)
from lilavati.llm.providers import ModelProvider, ModelSpec

OUT = Path("results/v2")
MAX_ERRORS_IN_A_ROW = 5
# Sent with every request of every arm. Qwen 3.8 returns no reasoning on Groq unless it is asked for.
CLAUDE = {"thinking": {"type": "adaptive", "display": "summarized"}, "output_config": {"effort": "medium"}}
REASONING: dict[str, dict[str, Any]] = {
    "claude-opus-5-6": CLAUDE,
    "claude-sonnet-5-6": CLAUDE,
    "claude-haiku-5-5": CLAUDE,
    "openai/gpt-oss-120b": {"reasoning_effort": "medium"},
    "openai/gpt-oss-20b": {"reasoning_effort": "medium"},
    "qwen/qwen3.8-27b": {"reasoning_effort": "medium", "reasoning_format": "parsed"},
}


def answer(case: BenchmarkTestCase, arm: str, spec: ModelSpec, rounds: int,
           transport: httpx.BaseTransport | None = None, via_claude_code: bool = False) -> dict[str, Any]:
    """One result record: the reply, its score, the tool calls and the token use of every turn."""
    t0 = time.time()
    res = claude_code.ask(case, arm, spec.model_name) if via_claude_code else run_case(
        case, spec, max_tool_rounds=rounds, transport=transport, tools=tools_for(arm),
        prompt=build_prompt_v2(case, arm), system_prompt=SYSTEM_PROMPTS[arm], answer_schema=submit_schema_v2(case))
    score = BenchmarkRunner([case])._score_case_accuracy(case, res["parsed"] or {})
    return {"model": spec.model_name, "arm": arm, "case": case.case_id, "track": case.track,
            "case_hash": case_content_hash(case), "prompt_version": V2_PROMPT_VERSION, "score": score,
            "seconds": round(time.time() - t0, 2), **res}


def load(path: Path) -> dict[tuple[int, str, str], dict[str, Any]]:
    """The last record of each (sample, case, arm); a retried provider error is replaced by its retry."""
    if not path.exists():
        return {}
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    return {(r["sample"], r["case"], r["arm"]): r for r in rows}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True, choices=sorted(REASONING))
    ap.add_argument("--arms", nargs="+", choices=ARMS, default=list(ARMS))
    ap.add_argument("--per-track", type=int, default=30)
    ap.add_argument("--seed", type=int, default=2027)
    ap.add_argument("--samples", type=int, default=1)
    ap.add_argument("--max-tokens", type=int, default=16384)
    ap.add_argument("--max-tool-rounds", type=int, default=8)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--claude-code", action="store_true", help="use this machine's Claude login, not an API key")
    ap.add_argument("--stop-at-usage", type=float, default=0.8, help="with --claude-code: share of the plan window")
    ap.add_argument("--pilot", action="store_true", help="write to results/v2/pilot (never analysed)")
    args = ap.parse_args()

    claude = args.model.startswith("claude-")
    provider, base_url, key_env = (
        (ModelProvider.ANTHROPIC, None, "ANTHROPIC_API_KEY") if claude else PROVIDERS["groq"])
    temperature = None if claude else 0.0
    if args.claude_code and not claude:
        ap.error("--claude-code needs a Claude model")
    if not args.claude_code and not os.environ.get(key_env):
        raise SystemExit(f"{key_env} is not set")
    spec = ModelSpec(provider=provider, model_name=args.model, base_url=base_url, api_key_env_var=key_env,
                     temperature=temperature, max_tokens=args.max_tokens, timeout_seconds=600.0,
                     max_retries=6, retry_backoff_seconds=5.0, extra_body=REASONING[args.model])
    path = (OUT / "pilot" if args.pilot else OUT) / f"{args.model.replace('/', '_')}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    settings = {"script": "scripts/run_benchmark_v2.py", "provider": "anthropic" if claude else "groq", "model": args.model, "arms": args.arms,
                "case_set": "v2", "seed": args.seed, "per_track": args.per_track, "samples": args.samples,
                "temperature": temperature, "max_tokens": args.max_tokens,
                "max_tool_rounds": args.max_tool_rounds, "extra_body": REASONING[args.model],
                "status": "pilot" if args.pilot else "current"}
    if args.claude_code:  # Claude Code, not this script, sets the output limit and the number of tool rounds
        settings |= {"provider": "claude_code", "claude_code_version": claude_code.version(), "max_tokens": None,
                     "max_tool_rounds": None, "extra_body": {"effort": claude_code.EFFORT}}
    meta_path = path.with_suffix(".meta.json")
    fixed = ("provider", "seed", "temperature", "max_tokens", "max_tool_rounds", "extra_body")
    if meta_path.exists():
        old = json.loads(meta_path.read_text())
        changed = [k for k in fixed if old[k] != settings[k]]
        if changed or old["prompt_version"] != V2_PROMPT_VERSION:
            raise SystemExit(f"{path} was run with other settings ({', '.join(changed) or 'prompt'}); move it first")
    meta_path.write_text(json.dumps({**run_metadata(**settings), "prompt_version": V2_PROMPT_VERSION}, indent=2) + "\n")

    done = load(path)
    todo = [(s, c, a) for s in range(args.samples) for c in generate_cases_v2(args.seed, args.per_track)
            for a in args.arms
            if (s, c.case_id, a) not in done or classify_outcome(done[(s, c.case_id, a)]) == "error"]
    print(f"{args.model}: {len(todo)} to run, {len(done)} stored", flush=True)
    lock, stop, streak = threading.Lock(), threading.Event(), [0]

    def work(item: tuple[int, BenchmarkTestCase, str]) -> None:
        if stop.is_set():
            return
        sample, case, arm = item
        rec = {"sample": sample, **answer(case, arm, spec, args.max_tool_rounds, via_claude_code=args.claude_code)}
        why, used = rec.pop("provider_message"), rec.pop("plan_usage", None)  # shown, not stored
        kind = classify_outcome(rec)
        with lock:
            with path.open("a") as fh:
                fh.write(json.dumps(rec, default=str) + "\n")
            streak[0] = streak[0] + 1 if kind == "error" else 0
            if streak[0] >= MAX_ERRORS_IN_A_ROW or (used or 0) >= args.stop_at_usage:
                stop.set()
            tokens = sum((t["usage"] or {}).get("total_tokens", 0) for t in rec["turns"])
            print(f"{case.case_id} {arm:<6} {kind:<11} {rec['score']:.2f} {tokens:>6} tok "
                  f"{'' if used is None else f'plan {used:.0%} '}"
                  f"{rec['raw'][:60] + ' ' + (why or '') if kind == 'error' else ''}", flush=True)

    with ThreadPoolExecutor(args.workers) as pool:
        list(pool.map(work, todo))
    if stop.is_set():
        raise SystemExit("stopped: repeated provider errors, or the plan usage limit set for this run (see above); run the same command to continue")


if __name__ == "__main__":
    main()
