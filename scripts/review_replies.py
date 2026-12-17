"""Review the stored model replies the way a practitioner would (`lilavati.bench.review`).

Reviews every reply on the accounting-identity and bond tracks in the current generated-case result files
(results/manifest.json), with no API calls, and prints the findings per model and arm. With --show, prints
the written review of one reply.

    uv run python scripts/review_replies.py
    uv run python scripts/review_replies.py --show qwen/qwen3.8-27b tools GEN-S2026-N4-T1-000
"""

from __future__ import annotations

import argparse
from collections import Counter

from lilavati.bench.review import FAULTS, review_results

KINDS = ["no_answer", "missing_key", "wrong_value", "misread_input", "changed_after_tool",
         "transcription", "repeated_call", "tool_error", "consistent_with"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--results", default="results", help="results directory with manifest.json")
    parser.add_argument("--show", nargs=3, metavar=("MODEL", "ARM", "CASE"), help="print one written review")
    args = parser.parse_args()
    reports = review_results(args.results)

    if args.show:
        model, arm, case = args.show
        match = [r for r in reports if r.model == model and r.arm == arm and r.case_id == case]
        if not match:
            raise SystemExit(f"no reviewed reply for {model} / {arm} / {case}")
        print(match[0].to_text())
        return

    rows: dict[tuple[str, str], Counter[str]] = {}
    for r in reports:
        c = rows.setdefault((r.model or "?", r.arm), Counter())
        c["replies"] += 1
        c["with faults"] += bool(r.faults)
        c.update(f.kind for f in r.findings)
    used = [k for k in KINDS if any(c[k] for c in rows.values())]
    head = ["model", "arm", "replies", "with faults", *used]
    width = max(len(m) for m, _ in rows) + 2
    print(f"{head[0]:<{width}}{head[1]:<10}" + "".join(f"{h:>{max(len(h), 7) + 2}}" for h in head[2:]))
    for (model, arm), c in sorted(rows.items()):
        print(f"{model:<{width}}{arm:<10}" + "".join(f"{c[h]:>{max(len(h), 7) + 2}}" for h in head[2:]))
    total = sum(rows.values(), Counter())
    print(f"\n{total['replies']} replies reviewed, {total['with faults']} with faults "
          f"(fault classes: {', '.join(k for k in KINDS if k in FAULTS)}; the rest are notes).")


if __name__ == "__main__":
    main()
