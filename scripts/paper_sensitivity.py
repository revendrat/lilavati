"""How far the v1 benchmark's headline depends on one model, one track or the token limit; no API calls.

Recomputed from the stored replies behind scripts/paper_statistics.py. Writes results/paper_sensitivity.json.

    uv run python scripts/paper_sensitivity.py [--check]
"""

from __future__ import annotations

import json
import math
import random
import statistics
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parent))
from paper_statistics import MODELS, N_BOOT, SEED, _entries, benchmark  # noqa: E402

from lilavati.bench.analysis import load_records  # noqa: E402
from lilavati.bench.generator import generate_cases  # noqa: E402
from lilavati.bench.llm_eval import case_index, classify_outcome  # noqa: E402

OUT = Path("results/paper_sensitivity.json")


def interval(groups: list[list[float]]) -> dict[str, Any]:
    rng = random.Random(SEED)
    sums = [(sum(g), len(g)) for g in groups if g]
    boots = []
    for _ in range(N_BOOT):
        draw = rng.choices(sums, k=len(sums))
        boots.append(sum(s for s, _ in draw) / sum(n for _, n in draw))
    boots.sort()
    flat = [d for g in groups for d in g]
    return {"pairs": len(flat), "clusters": len(sums), "mean_diff": round(statistics.mean(flat), 4),
            "ci95": [round(boots[int(0.025 * N_BOOT)], 4), round(boots[int(0.975 * N_BOOT)], 4)]}


def build() -> dict[str, Any]:
    cases = generate_cases(2026, 4)
    index = case_index(cases)
    runs = {(e["model"], e.get("arm", "no_tools")): {index[r["case"]].case_id: r for r in load_records(e["path"])}
            for e in _entries()}
    ids = [c.case_id for c in cases]
    track = {c.case_id: c.track for c in cases}

    def diffs(models: list[str], keep: Callable[[dict[str, Any]], bool], key: Callable[[str], str]) -> list[list[float]]:
        out: dict[str, list[float]] = {}
        for cid in ids:
            for m in models:
                base = runs[(m, "no_tools")][cid]
                if keep(base):
                    out.setdefault(key(cid), []).append(runs[(m, "tools")][cid]["score"] - base["score"])
        return list(out.values())

    def every(_: dict[str, Any]) -> bool:
        return True

    def finished(r: dict[str, Any]) -> bool:
        return classify_outcome(r) != "truncated"

    p = sorted((v["p_two_sided"], m) for m, v in benchmark()["sign_tests"].items())
    holm, worst = {}, 0.0
    for i, (value, m) in enumerate(p):
        worst = max(worst, min(1.0, (len(p) - i) * value))
        holm[m] = round(worst, 4)
    without_q38 = [m for m in MODELS if m != "qwen/qwen3.8-27b"]
    done = [r["score"] for m in without_q38 for r in runs[(m, "no_tools")].values() if finished(r)]
    book = [c for c in cases if c.track == "track6_microstructure"]
    loose = sum(all(math.isclose(x, c.expected_values["microprice"], rel_tol=c.tolerance)
                    for x in (c.context_data["bid_price"], c.context_data["ask_price"])) for c in book)
    return {
        "as_published": interval(diffs(MODELS, every, str)),
        "leaving_out_one_model": {m: interval(diffs([x for x in MODELS if x != m], every, str)) for m in MODELS},
        "resampling_tracks": interval(diffs(MODELS, every, track.__getitem__)),
        "no_tool_reply_not_truncated": interval(diffs(MODELS, finished, str)),
        "no_tool_reply_not_truncated_without_qwen3.8": interval(diffs(without_q38, finished, str)),
        "no_tool_accuracy_when_not_truncated_without_qwen3.8": {"mean": round(statistics.mean(done), 4), "n": len(done)},
        "holm_adjusted_sign_tests": holm,
        "no_tool_replies_with_visible_reasoning": {
            m: {"with_think_tag": sum("<think>" in r["raw"] for r in runs[(m, "no_tools")].values()),
                "mean_characters": round(statistics.mean(len(r["raw"]) for r in runs[(m, "no_tools")].values()))}
            for m in MODELS},
        "microprice_questions_where_bid_and_ask_both_score_right": {"n": loose, "of": len(book)},
        "stored_tool_calls": {
            "n": sum(len(r["tool_calls"]) for m in MODELS for r in runs[(m, "tools")].values()),
            "with_validation_status": sum("validation" in (t.get("output") or {}) for m in MODELS
                                          for r in runs[(m, "tools")].values() for t in r["tool_calls"])},
    }


def main() -> None:
    text = json.dumps(build(), indent=2) + "\n"
    if "--check" in sys.argv[1:]:
        if not OUT.exists() or OUT.read_text() != text:
            raise SystemExit(f"stale: {OUT}")
        print(f"{OUT} is up to date")
        return
    OUT.write_text(text)
    print(text)


if __name__ == "__main__":
    main()
