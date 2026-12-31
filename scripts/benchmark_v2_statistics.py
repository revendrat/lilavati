"""Statistics of the benchmark v2 runs (``results/v2/*.jsonl``); no model calls.

Fixed before any v2 model run (2026-12-30):

- Primary: the mean paired difference in item score between arms mcp and python, pooled over models, with a
  95% bootstrap interval that resamples questions within each track (a question's models and samples stay
  together). Secondary: mcp - none and python - none; the same per model; the share of items with every field
  right; the pooled difference leaving out one model at a time.
- A question enters a comparison only if every compared arm has a non-provider-error record for it.
- Truncated, unparsable and rejected replies score 0, as in v1; a sensitivity line drops pairs in which either
  reply was cut off by the token limit.
- Order of runs (2026-12-30, after a 15-answer connection test of Claude Haiku 5.5 in which every answer was
  right): Haiku answers all 150 questions first. Larger models follow only if Haiku without tools leaves room to
  improve. Haiku's results are reported either way.

Added after seeing the results (2026-12-31), and labelled so in the paper:

- ``tracing``: is every number a tool arm submitted among the numbers its tools returned (within 1e-6
  relative)? A question is flagged if a numeric field is missing, is not a number or matches none of them.
  The tools' validation notes are left out. A match shows where a number came from, not that it is right.
- ``list_price_usd``: the cost Claude Code reports per reply, at list price and with its prompt caching, so it
  depends on the order of the runs.
- ``misses_without_tools`` (added 2027-01-01): for each question the no-tools arm did not get fully right, the
  wrong numeric fields and their relative errors, and how many questions have every error within 0.1 per cent.

    uv run python scripts/benchmark_v2_statistics.py [--check]
"""

from __future__ import annotations

import json
import math
import random
import re
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from lilavati.bench.datasets import BenchmarkTestCase
from lilavati.bench.llm_eval import classify_outcome
from lilavati.bench.v2 import generate_cases_v2

SRC = Path("results/v2")
OUT = SRC / "statistics.json"
PAIRS = (("mcp", "python"), ("mcp", "none"), ("python", "none"))
N_BOOT, SEED = 5000, 0
CASES_SEED, PER_TRACK = 2027, 30
TRACE_TOL = 1e-6
NEAR = 1e-3
NUMBER = re.compile(r"-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?")
Row = dict[str, Any]


def load() -> list[Row]:
    last: dict[tuple[Any, ...], Row] = {}
    for p in sorted(SRC.glob("*.jsonl")):
        for line in p.read_text().splitlines():
            r = json.loads(line)
            last[(r["model"], r["sample"], r["case"], r["arm"])] = r
    return [{**r, "outcome": classify_outcome(r), "all_right": float(r["score"] == 1.0)} for r in last.values()]


def paired(rows: list[Row], a: str, b: str, metric: str = "score", drop_truncated: bool = False) -> Row | None:
    by: dict[tuple[Any, ...], dict[str, Row]] = defaultdict(dict)
    for r in rows:
        if r["outcome"] != "error":
            by[(r["track"], r["case"], r["model"], r["sample"])][r["arm"]] = r
    diffs: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for (track, case, _, _), arms in by.items():
        if a in arms and b in arms and not (drop_truncated and "truncated" in (arms[a]["outcome"], arms[b]["outcome"])):
            diffs[track][case].append(arms[a][metric] - arms[b][metric])
    flat = [d for t in diffs.values() for q in t.values() for d in q]
    if not flat:
        return None
    rng = random.Random(SEED)
    clusters = {t: [(sum(q), len(q)) for q in diffs[t].values()] for t in sorted(diffs)}
    boots = []
    for _ in range(N_BOOT):
        draw = [x for qs in clusters.values() for x in rng.choices(qs, k=len(qs))]
        boots.append(sum(s for s, _ in draw) / sum(n for _, n in draw))
    boots.sort()
    means = [statistics.mean(q) for t in diffs.values() for q in t.values()]
    return {"pairs": len(flat), "questions": len(means), "mean_diff": round(statistics.mean(flat), 4),
            "ci95": [round(boots[int(0.025 * N_BOOT)], 4), round(boots[int(0.975 * N_BOOT) - 1], 4)],
            "questions_better": sum(m > 1e-12 for m in means), "questions_worse": sum(m < -1e-12 for m in means)}


def returned_numbers(output: Any) -> list[float]:
    """Every number in a tool's output, printed text included."""
    if isinstance(output, bool) or output is None:
        return []
    if isinstance(output, (int, float)):
        return [float(output)]
    if isinstance(output, str):
        return [float(x) for x in NUMBER.findall(re.sub(r"(?<=\d),(?=\d{3})", "", output))]
    if isinstance(output, dict):
        return [n for k, v in output.items() if k != "validation" for n in returned_numbers(v)]
    return [n for v in output for n in returned_numbers(v)]


def untraced(row: Row, fields: list[str]) -> list[str]:
    """The numeric fields whose submitted value no tool returned."""
    pool = [n for call in row["tool_calls"] for n in returned_numbers(call.get("output"))]

    def traced(value: Any) -> bool:
        return isinstance(value, (int, float)) and not isinstance(value, bool) and any(
            math.isclose(value, n, rel_tol=TRACE_TOL, abs_tol=1e-9) for n in pool)

    return [f for f in fields if not traced((row["parsed"] or {}).get(f))]


def tracing(rows: list[Row], fields: dict[str, list[str]]) -> Row:
    ok = [r for r in rows if r["outcome"] != "error"]
    bad = [(untraced(r, fields[r["case"]]), r["score"] < 1.0) for r in ok]
    return {"questions": len(ok), "numeric_fields": sum(len(fields[r["case"]]) for r in ok),
            "fields_not_traced": sum(len(u) for u, _ in bad),
            "flagged_and_wrong": sum(bool(u) and w for u, w in bad),
            "flagged_but_right": sum(bool(u) and not w for u, w in bad),
            "wrong_but_not_flagged": sum(not u and w for u, w in bad)}


def misses(rows: list[Row], cases: dict[str, BenchmarkTestCase]) -> Row:
    """Wrong fields of the answered questions with a score below one, with (submitted - key) / |key|.

    A field that is not a number, a wrong yes-or-no field and a key of zero have no relative error (None),
    and such a question is never counted as a near miss."""
    out: dict[str, dict[str, float | None]] = {}
    for r in rows:
        if r["outcome"] != "answered" or r["score"] >= 1.0:
            continue
        case, given = cases[r["case"]], r["parsed"] or {}
        wrong: dict[str, float | None] = {}
        for key, want in case.expected_values.items():
            got = given.get(key)
            number = isinstance(got, (int, float)) and not isinstance(got, bool)
            if isinstance(want, bool):
                if got is not want:
                    wrong[key] = None
            elif not number or abs(got - want) > case.tolerance * max(abs(want), 1e-12):
                wrong[key] = round((got - want) / abs(want), 6) if number and want else None
        out[r["case"]] = wrong
    near = sum(bool(w) and all(e is not None and abs(e) <= NEAR for e in w.values()) for w in out.values())
    return {"questions": len(out), "every_error_within_0.1_per_cent": near,
            "wrong_fields": dict(sorted(Counter(k for w in out.values() for k in w).items())),
            "by_question": dict(sorted(out.items()))}


def cell(rows: list[Row]) -> Row:
    ok = [r for r in rows if r["outcome"] != "error"]
    usage = [sum((t["usage"] or {}).get("total_tokens", 0) for t in r["turns"]) for r in ok]
    return {"n": len(ok), "provider_errors": len(rows) - len(ok),
            "mean_score": round(statistics.mean(r["score"] for r in ok), 4) if ok else None,
            "all_fields_right": round(statistics.mean(r["all_right"] for r in ok), 4) if ok else None,
            "outcomes": dict(sorted(Counter(r["outcome"] for r in ok).items())),
            "median_tokens": statistics.median(usage) if usage else None,
            "list_price_usd": round(sum((t["usage"] or {}).get("list_price_usd") or 0 for r in ok for t in r["turns"]), 4),
            "items_with_reasoning": sum(any(t["reasoning"] or (t["usage"] or {}).get("thinking_tokens") for t in r["turns"]) for r in ok)}


def analyse(rows: list[Row]) -> Row:
    models, tracks = sorted({r["model"] for r in rows}), sorted({r["track"] for r in rows})
    arms = sorted({r["arm"] for r in rows})

    def pick(**kw: str) -> list[Row]:
        return [r for r in rows if all(r[k] == v for k, v in kw.items())]

    comparisons = {}
    for a, b in PAIRS:
        comparisons[f"{a} - {b}"] = {
            "pooled": paired(rows, a, b), "pooled_all_fields_right": paired(rows, a, b, "all_right"),
            "pooled_without_truncated_pairs": paired(rows, a, b, drop_truncated=True),
            "by_model": {m: paired(pick(model=m), a, b) for m in models},
            "by_track": {t: paired(pick(track=t), a, b) for t in tracks},
            "leaving_out": {m: paired([r for r in rows if r["model"] != m], a, b) for m in models}}
    return {"cells": {m: {a: cell(pick(model=m, arm=a)) for a in arms} for m in models},
            "by_track": {t: {a: cell(pick(track=t, arm=a)) for a in arms} for t in tracks},
            "comparisons": comparisons}


def main() -> None:
    rows = load()
    if not rows:
        raise SystemExit("no v2 results yet: run scripts/run_benchmark_v2.py")
    cases = {c.case_id: c for c in generate_cases_v2(CASES_SEED, PER_TRACK)}
    fields = {i: [k for k, v in c.expected_values.items() if not isinstance(v, bool)] for i, c in cases.items()}
    traced = {a: tracing([r for r in rows if r["arm"] == a], fields) for a in ("python", "mcp")}
    missed = misses([r for r in rows if r["arm"] == "none"], cases)
    text = json.dumps({**analyse(rows), "tracing": traced, "misses_without_tools": missed}, indent=2) + "\n"
    if "--check" in sys.argv[1:]:
        if not OUT.exists() or OUT.read_text() != text:
            raise SystemExit(f"stale: {OUT}")
        print(f"{OUT} is up to date")
        return
    OUT.write_text(text)
    print(text)


if __name__ == "__main__":
    main()
