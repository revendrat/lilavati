"""Statistics quoted in the QRD 2027 paper (paper/qrd2027/) that results/ANALYSIS.md does not give.

No API calls: everything is computed from stored replies listed in results/manifest.json. Writes
results/paper_statistics.json and prints it.

    uv run python scripts/paper_statistics.py           # writes the file
    uv run python scripts/paper_statistics.py --check   # fails if the file is stale

What it adds to ANALYSIS.md:

- per-track item means without and with tools for the four models that have both arms;
- a pooled paired difference over all four models (80 pairs), with a case-clustered bootstrap
  (resampling the 20 questions, so a question's four pairs move together);
- exact two-sided sign tests on the questions that got better or worse with tools: per model (20
  questions each), and pooled at the question level (the sign of each question's mean difference over
  the four models). The 80 pairs are counted, not tested: a question's four pairs are not independent,
  and a sign test over them would ignore the clustering the bootstrap respects (it gave p = 0.002 where
  the question-level test gives 0.30);
- a decomposition of each run's lost score into non-answers by class and wrong answers;
- the real-filing pilots: exact McNemar test for model-computed vs code-computed ratios, and
  Clopper-Pearson bounds on the error rate (the upper end of the two-sided 95% interval, i.e. a one-sided
  97.5% bound). For the line items the bound is given over every reading and over one sample per
  (filing, model), since the three samples re-read the same items.
"""

from __future__ import annotations

import json
import random
import statistics
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

from scipy.stats import beta, binomtest

from lilavati.bench.analysis import load_records
from lilavati.bench.generator import generate_cases
from lilavati.bench.llm_eval import case_index, classify_outcome
from lilavati.bench.runner import BenchmarkRunner

RESULTS = Path("results")
OUT = RESULTS / "paper_statistics.json"
N_BOOT, SEED = 5000, 0
TIE = 1e-12  # a question's summed score difference within this of zero counts as unchanged (float noise)
MODELS = ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.6-27b", "qwen/qwen3.8-27b"]


def _entries() -> list[dict[str, Any]]:
    return [e for e in json.loads((RESULTS / "manifest.json").read_text())["files"]
            if e["status"] == "current" and e.get("case_set") == "generated" and e["prompt_version"] == "v3"]


def _cp_upper(k: int, n: int, level: float = 0.95) -> float:
    """Two-sided Clopper-Pearson upper bound for a binomial proportion with k events in n trials."""
    return 1.0 if k == n else float(beta.ppf(1 - (1 - level) / 2, k + 1, n - k))


def benchmark() -> dict[str, Any]:
    cases = generate_cases(2026, 4)
    index = case_index(cases)
    runs: dict[tuple[str, str], dict[str, dict[str, Any]]] = {}
    for e in _entries():
        recs = load_records(e["path"])
        runs[(e["model"], e.get("arm", "no_tools"))] = {index[r["case"]].case_id: r for r in recs}

    # Per-track item means, pooled over the four models with both arms.
    per_track: dict[str, dict[str, float]] = {}
    for arm in ("no_tools", "tools"):
        by_track: dict[str, list[float]] = defaultdict(list)
        for m in MODELS:
            for cid, r in runs[(m, arm)].items():
                by_track[index[cid].track].append(r["score"])
        for t, v in sorted(by_track.items()):
            per_track.setdefault(t, {})[arm] = round(statistics.mean(v), 4)
            per_track[t]["n"] = len(v)
    runner = BenchmarkRunner()
    cf: dict[str, list[float]] = defaultdict(list)
    for c in cases:
        cf[c.track].append(runner._score_case_accuracy(
            c, {k: (True if isinstance(v, bool) else 0.0) for k, v in c.expected_values.items()}))
    for t, v in cf.items():
        per_track[t]["content_free"] = round(statistics.mean(v), 4)

    # Pooled paired difference with a case-clustered bootstrap.
    ids = sorted(c.case_id for c in cases)
    diffs = {cid: [runs[(m, "tools")][cid]["score"] - runs[(m, "no_tools")][cid]["score"] for m in MODELS]
             for cid in ids}
    flat = [d for cid in ids for d in diffs[cid]]
    rng = random.Random(SEED)
    boots = sorted(statistics.mean(d for cid in rng.choices(ids, k=len(ids)) for d in diffs[cid])
                   for _ in range(N_BOOT))
    pooled = {
        "n_pairs": len(flat), "n_clusters": len(ids), "mean_diff": round(statistics.mean(flat), 4),
        "ci95_case_clustered": (round(boots[int(0.025 * N_BOOT)], 4), round(boots[int(0.975 * N_BOOT)], 4)),
        "improved": sum(d > 0 for d in flat), "same": sum(d == 0 for d in flat),
        "worse": sum(d < 0 for d in flat),
    }
    # Question level: one sign per question (its summed difference over the four models), so the test
    # treats the 20 questions, not the 80 dependent pairs, as the independent units.
    q_sum = [sum(diffs[cid]) for cid in ids]
    q_up, q_down = sum(s > TIE for s in q_sum), sum(s < -TIE for s in q_sum)
    pooled["question_level"] = {
        "improved": q_up, "same": len(ids) - q_up - q_down, "worse": q_down,
        "sign_test_p": round(binomtest(q_up, q_up + q_down).pvalue, 6),
    }

    sign_tests = {}
    for i, m in enumerate(MODELS):
        up = sum(diffs[cid][i] > 0 for cid in ids)
        down = sum(diffs[cid][i] < 0 for cid in ids)
        sign_tests[m] = {"improved": up, "worse": down,
                         "p_two_sided": round(binomtest(up, up + down).pvalue, 6) if up + down else None}

    # Where the lost score goes: non-answers by class vs wrong answers among answered items.
    losses = {}
    for (m, arm), recs in sorted(runs.items()):
        lost: dict[str, float] = defaultdict(float)
        for r in recs.values():
            kind = classify_outcome(r)
            lost["wrong_answer" if kind == "answered" else kind] += 1 - r["score"]
        total = sum(lost.values())
        losses[f"{m} | {arm}"] = {"lost_items": round(total, 4), "n": len(recs),
                                  **{k: round(v, 4) for k, v in sorted(lost.items())}}

    # The paired gain split by cause: items recovered (+) or newly lost (-) per outcome class,
    # no-tools loss minus tools loss; the classes sum to the change in items lost.
    gain_by_cause = {}
    for m in MODELS:
        base = losses.get(f"{m} | no_tools")
        tool = losses.get(f"{m} | tools")
        if base is None or tool is None:
            continue
        classes = sorted({k for k in (*base, *tool) if k not in ("lost_items", "n")})
        split = {k: round(base.get(k, 0.0) - tool.get(k, 0.0), 4) for k in classes}
        gain_by_cause[m] = {"items_gained": round(base["lost_items"] - tool["lost_items"], 4),
                            "n": base["n"], **split}
    return {"per_track_pooled_4_models": per_track, "pooled_paired_tools_minus_no_tools": pooled,
            "sign_tests": sign_tests, "loss_decomposition": losses, "gain_by_cause": gain_by_cause}


def filings() -> dict[str, Any]:
    rows = [json.loads(line) for p in sorted((RESULTS / "filings").glob("f1_*.jsonl")) for line in p.open()]
    a = {(r["ticker"], r["model"], r["sample"]): r for r in rows if r["arm"] == "A_llm_alone"}
    b = {(r["ticker"], r["model"], r["sample"]): r for r in rows if r["arm"] == "B_llm_extracts_lilavati_computes"}
    keys = sorted(set(a) & set(b))
    # Line items: arm A's reading (arm B asks for the same items again; both are reported).
    items_ok = sum(r["items_correct"] for r in a.values())
    items_n = sum(r["items_total"] for r in a.values())
    items_ok_b = sum(r["items_correct"] for r in b.values())
    items_n_b = sum(r["items_total"] for r in b.values())
    # One sample per (filing, model): the samples re-read the same items, so these are the distinct readings.
    first_sample: dict[tuple[str, str], int] = {}
    for t, m, s in a:
        first_sample[(t, m)] = min(s, first_sample.get((t, m), s))
    first = [a[(t, m, s)] for (t, m), s in first_sample.items()]
    items_ok_1 = sum(r["items_correct"] for r in first)
    items_n_1 = sum(r["items_total"] for r in first)
    a_ok = b_ok = n = only_a = only_b = 0
    for k in keys:
        for ratio, ok_a in a[k]["ratio_ok"].items():
            ok_b = b[k]["ratio_ok"][ratio]
            n += 1
            a_ok += ok_a
            b_ok += ok_b
            only_a += ok_a and not ok_b
            only_b += ok_b and not ok_a
    mcnemar = binomtest(only_b, only_a + only_b).pvalue if only_a + only_b else None
    ext = [json.loads(line) for p in sorted((RESULTS / "extraction").glob("x2_*.jsonl")) for line in p.open()]
    ext = [r for r in ext if not r.get("provider_error") and r["arm"] == "single" and r.get("temperature", 0.0) == 0.0]
    e_n = sum(r["n_figures"] for r in ext)
    e_bad = sum(len(r["unresolved"]) + len(r["wrong_but_accepted"]) for r in ext)
    return {
        "filing_comparison": {
            "records": len(rows), "items_correct": items_ok, "items_total": items_n,
            "items_correct_arm_b": items_ok_b, "items_total_arm_b": items_n_b,
            "items_error_upper95": round(_cp_upper(items_n - items_ok, items_n) if items_ok < items_n
                                         else 1 - (0.025 ** (1 / items_n)), 4),
            "items_correct_one_sample": items_ok_1, "items_total_one_sample": items_n_1,
            "items_error_upper95_one_sample": round(_cp_upper(items_n_1 - items_ok_1, items_n_1)
                                                    if items_ok_1 < items_n_1 else 1 - (0.025 ** (1 / items_n_1)), 4),
            "ratio_pairs": n, "ratios_model_computed_correct": a_ok, "ratios_code_computed_correct": b_ok,
            "discordant_model_only": only_a, "discordant_code_only": only_b,
            "mcnemar_exact_p": None if mcnemar is None else round(mcnemar, 4),
        },
        "extraction_single_pass_t0": {
            "figures": e_n, "not_correct": e_bad,
            "error_upper95": round(1 - (0.025 ** (1 / e_n)), 4) if e_bad == 0 else round(_cp_upper(e_bad, e_n), 4),
        },
    }


def main() -> None:
    out = json.dumps({"benchmark": benchmark(), "filings": filings()}, indent=2) + "\n"
    if "--check" in sys.argv[1:]:
        if not OUT.exists() or OUT.read_text() != out:
            raise SystemExit("stale: results/paper_statistics.json; run scripts/paper_statistics.py")
        print("results/paper_statistics.json is up to date")
        return
    OUT.write_text(out)
    print(out)


if __name__ == "__main__":
    main()
