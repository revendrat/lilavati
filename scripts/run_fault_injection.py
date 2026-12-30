"""Inject known errors into real 10-K figures and measure what the identity checks catch.

No model is called. The clean figures are the XBRL truths stored with the extraction study
(``results/extraction/x2_*``: five 10-Ks). One figure at a time is replaced by a plausible misreading;
``diagnose_identities`` then sees only the figures, never which one was changed. Reported per error type:

- detected: at least one identity fails;
- named: the changed figure is among the smallest explanations;
- pinpointed: it is the only explanation, and the implied value equals the truth;

Repair is not measured: it needs a model to re-read the source.

Each case is also predicted from the identities' coefficients alone (``coverage_map``), before any value is
seen: an error in one figure is caught if some identity uses the figure, and the figures it cannot be told
apart from are those whose coefficient columns are proportional to its own. ``map_agrees`` records whether
the diagnosis named exactly the predicted figures. The map assumes identities that hold on the true figures
and errors larger than the rounding tolerance.

Error types: ``prior_year`` (the next column of the line the model quoted), ``transpose`` (two adjacent
unequal digits swapped), ``digit`` (one digit changed), ``sign`` (sign flipped), ``scale`` (thousands
read as millions, x1000). Two further checks bound the method: clean figures (false alarms), and every
figure taken from the prior-year column at once (a consistent misreading).

    uv run python scripts/run_fault_injection.py            # writes results/fault_injection/
    uv run python scripts/run_fault_injection.py --check    # fails if the stored summary is stale
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sys
from collections import defaultdict
from collections.abc import Iterable
from fractions import Fraction
from pathlib import Path
from typing import Any

from lilavati.core.invariants import applicable_identities, diagnose_identities

SRC = Path("results/extraction")
OUT = Path("results/fault_injection")
TYPES = ("prior_year", "transpose", "digit", "sign", "scale")
SEED = 2027


def load() -> dict[str, dict[str, Any]]:
    """ticker -> truth and prior-year values (from the lines models quoted, where they show one)."""
    out: dict[str, dict[str, Any]] = {}
    for path in sorted(SRC.glob("x2_*.jsonl")):
        for line in path.open():
            rec = json.loads(line)
            entry = out.setdefault(rec["ticker"], {"truth": rec["truth"], "prior": {}})
            for call in rec.get("transcript", []):
                body = re.search(r"\{.*\}", re.sub(r"<think>.*?</think>", "", call["reply"], flags=re.S), re.S)
                try:
                    reply = json.loads(body.group(0)) if body else {}
                except json.JSONDecodeError:
                    continue
                for fig, item in reply.items():
                    if isinstance(item, dict) and fig in rec["truth"] and fig not in entry["prior"]:
                        prior = next_column(str(item.get("quote", "")), rec["truth"][fig])
                        if prior is not None:
                            entry["prior"][fig] = prior
    return out


def next_column(quote: str, value: float) -> float | None:
    """The number printed after ``value`` in ``quote`` (parentheses are negative)."""
    nums = [(-1.0 if m.group(1) else 1.0) * float(m.group(2).replace(",", ""))
            for m in re.finditer(r"(\()?\s*\$?\s*(\d{1,3}(?:,\d{3})+|\d+)", quote)]
    for i, n in enumerate(nums[:-1]):
        if abs(n) == abs(value):
            return nums[i + 1] if nums[i + 1] != value else None
    return None


def corrupt(kind: str, value: float, prior: float | None, rng: random.Random) -> float | None:
    digits, sign = str(int(abs(value))), -1.0 if value < 0 else 1.0
    if kind == "prior_year":
        return prior
    if kind == "sign":
        return -value if value else None
    if kind == "scale":
        return value * 1000 if value else None
    if kind == "transpose":
        spots = [i for i in range(len(digits) - 1) if digits[i] != digits[i + 1]]
        if not spots:
            return None
        i = rng.choice(spots)
        return sign * float(digits[:i] + digits[i + 1] + digits[i] + digits[i + 2:])
    i = rng.randrange(len(digits))
    new = rng.choice([d for d in "0123456789" if d != digits[i]])
    return sign * float(digits[:i] + new + digits[i + 1:])


def coverage_map(figures: Iterable[str], identities: dict[str, dict[str, float]]) -> dict[str, list[str]]:
    """figure -> the figures a single error in it would be blamed on; empty if no identity uses it."""
    names = list(identities)
    col = {f: [Fraction(str(identities[n].get(f, 0))) for n in names] for f in figures}

    def proportional(a: list[Fraction], b: list[Fraction]) -> bool:
        return all(x * w == y * z for x, y in zip(a, b, strict=True) for z, w in zip(a, b, strict=True))

    used = {f: c for f, c in col.items() if any(c)}
    return {f: sorted(g for g, d in used.items() if proportional(used[f], d)) if f in used else [] for f in col}


def run() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    rng = random.Random(SEED)
    rows: list[dict[str, Any]] = []
    clean, column, maps = {}, {}, {}
    for ticker, d in load().items():
        truth: dict[str, float] = d["truth"]
        blamed = maps[ticker] = coverage_map(truth, applicable_identities(truth))
        clean[ticker] = diagnose_identities(truth).consistent
        shifted = {k: d["prior"][k] for k in truth if k in d["prior"]}
        if applicable_identities(shifted):
            column[ticker] = {"figures": len(shifted), "identities": len(applicable_identities(shifted)),
                              "detected": not diagnose_identities(shifted).consistent}
        for fig, value in truth.items():
            for kind in TYPES:
                bad = corrupt(kind, value, d["prior"].get(fig), rng)
                if bad is None or bad == value:
                    continue
                diag = diagnose_identities({**truth, fig: bad})
                cands = [c.figures for c in diag.candidates]
                implied = diag.candidates[0].implied_values if len(cands) == 1 else None
                rows.append({"ticker": ticker, "figure": fig, "type": kind, "truth": value, "injected": bad,
                             "constrained": bool(blamed[fig]), "detected": not diag.consistent,
                             "named": [fig] in cands, "map_agrees": sorted(cands) == [[g] for g in blamed[fig]], "n_candidates": len(cands),
                             "pinpointed": cands == [[fig]] and implied is not None
                             and abs(implied[fig] - value) <= 0.5})
    sizes = [len(b) for m in maps.values() for b in m.values()]
    predicted = {"figures": len(sizes), "never_checked": sizes.count(0), "located": sizes.count(1),
                 "checked_not_located": sum(n > 1 for n in sizes),
                 "cases_agreeing": sum(r["map_agrees"] for r in rows), "cases": len(rows), "blamed": maps}
    return rows, {"seed": SEED, "coverage_map": predicted, "clean_filings_passed": clean, "whole_prior_year_column": column,
                  "overall": tally(rows), "constrained_only": tally([r for r in rows if r["constrained"]]),
                  "by_type": group(rows, "type"), "by_figure": group(rows, "figure"),
                  "by_ticker": group(rows, "ticker")}


def tally(rows: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(rows)
    det = [r for r in rows if r["detected"]]
    return {"n": n, **{k: sum(r[k] for r in rows) for k in ("detected", "named", "pinpointed")},
            "mean_candidates_when_detected": round(sum(r["n_candidates"] for r in det) / len(det), 2) if det else None}


def group(rows: list[dict[str, Any]], key: str) -> dict[str, Any]:
    by: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        by[r[key]].append(r)
    return {k: tally(v) for k, v in by.items()}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    rows, summary = run()
    text = json.dumps(summary, indent=2) + "\n"
    if args.check:
        if (OUT / "summary.json").read_text() != text:
            sys.exit("results/fault_injection/summary.json is stale")
        print("results/fault_injection/summary.json is up to date")
        return
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "summary.json").write_text(text)
    (OUT / "cases.json").write_text("[\n" + ",\n".join(json.dumps(r) for r in rows) + "\n]\n")
    print(text)


if __name__ == "__main__":
    main()
