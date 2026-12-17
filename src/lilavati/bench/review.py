"""Review a model's answer to a Līlāvatī-Bench case the way a practitioner reviews a colleague's work.

A reviewer does three things: recomputes the answer, finds where the model went wrong, and writes the
correct analysis with the working shown. `review_record` does this for one stored result record
(``results/*.jsonl``), so it needs no API key and calls no model:

1. **Recompute.** The correct answer comes from the same tools the tool arm offers
   (`lilavati.bench.tool_eval.TOOLS`), called with the case's own inputs. Each call and its output are
   kept as the working. If a recomputed value disagrees with the case's stored expected value, the
   review raises instead of reviewing against a wrong key.
2. **Find the faults.** Each finding has a class:

   - ``no_answer``: the run produced no answer (truncated, unparsable, rejected by the provider, or
     stopped at the tool-round limit).
   - ``missing_key`` and ``wrong_value``: an answer key is absent, or differs from the recomputed value
     by more than the case's tolerance (the scorer's rule).
   - ``misread_input``: a tool argument differs from the input it stands for, named field by field
     ("sign flipped", "100 times the input", or "differs"). This needs tool calls, so only tool-arm
     records can show it.
   - ``changed_after_tool``: the final answer differs from what the tool returned for the model's own
     arguments, beyond the tolerance.

   Notes (not faults): ``transcription`` (the answer equals the tool's output only to fewer digits,
   within the tolerance), ``repeated_call`` (identical calls, the symptom of a tool loop),
   ``tool_error`` (a call the tool rejected) and ``consistent_with`` (a named misreading reproduces a
   wrong number). A ``consistent_with`` note says that a misreading *would* give the model's number, not
   that the model made it: a final number alone cannot show the cause.
3. **Write the corrected analysis**: the tool calls with the case's inputs, their outputs, and the
   answer they give (`ReviewReport.to_text`).

Coverage: the accounting-identity track (balance sheet and cash reconciliation) and the bond-pricing
keys of the fixed-income track. Other keys are listed in ``not_reviewed``, never silently passed; other
tracks raise ``ValueError``. The reviewer is checked on planted faults whose classes are known by
construction and on the stored replies (``tests/test_review.py``); there is no published reference
for a reviewer, and the recomputed values are only as good as the engines, which are checked against
independent references (``docs/validation/``).
"""

from __future__ import annotations

import json
import math
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from lilavati.bench.datasets import BenchmarkTestCase, case_content_hash
from lilavati.bench.generator import generate_cases
from lilavati.bench.llm_eval import case_index, classify_outcome
from lilavati.bench.tool_eval import TOOLS

SUPPORTED_TRACKS = ("track1_three_statement", "track2_fixed_income")

FindingKind = Literal[
    "no_answer", "missing_key", "wrong_value", "misread_input", "changed_after_tool",
    "transcription", "repeated_call", "tool_error", "consistent_with",
]
FAULTS: frozenset[str] = frozenset(
    {"no_answer", "missing_key", "wrong_value", "misread_input", "changed_after_tool"}
)

# Tool arguments and where their true values come from: a key of the case's input data, or a
# convention the prompt states (the case prompt says "annual-pay"; KEY_DEFS says "annual coupons").
_FROM_PROMPT = object()
INPUTS: dict[str, dict[str, str | tuple[object, Any]]] = {
    "verify_balance_sheet": {"total_assets": "total_assets", "total_liabilities": "total_liabilities",
                             "shareholders_equity": "total_equity"},
    "reconcile_cash_flow": {"cash_start": "cash_start", "cfo": "cfo", "cfi": "cfi", "cff": "cff",
                            "cash_end": "cash_end"},
    "price_bond": {"face_value": "face_value", "coupon_rate": "coupon_rate", "ytm": "ytm",
                   "years_to_maturity": "maturity_years", "frequency": (_FROM_PROMPT, 1)},
}

# Answer key -> (tool that computes it, how to read it from the tool's output).
ANSWERS: dict[str, tuple[str, Callable[[dict[str, Any]], Any]]] = {
    "is_balanced": ("verify_balance_sheet", lambda out: bool(out["is_valid"])),
    "assets_equal_liab_equity": ("verify_balance_sheet", lambda out: bool(out["is_valid"])),
    "cash_reconciled": ("reconcile_cash_flow", lambda out: bool(out["reconciles"])),
    "bond_price": ("price_bond", lambda out: float(out["clean_price"])),
    "macaulay_duration_in_range": ("price_bond", lambda out: 4.0 <= float(out["macaulay_duration"]) <= 5.0),
}

_SAME = {"rel_tol": 1e-9, "abs_tol": 1e-12}  # an argument copied from the input is the same number


class Finding(BaseModel):
    kind: FindingKind
    key: str | None = Field(default=None, description="answer key, or tool.argument for inputs")
    detail: str
    observed: Any = None
    expected: Any = None

    @property
    def is_fault(self) -> bool:
        return self.kind in FAULTS


class Step(BaseModel):
    """One tool call of the corrected analysis."""

    tool: str
    arguments: dict[str, Any]
    output: dict[str, Any]


class ReviewReport(BaseModel):
    case_id: str
    track: str
    model: str | None
    arm: str
    outcome: str
    findings: list[Finding]
    corrected: dict[str, Any] = Field(description="correct value of every reviewed answer key")
    working: list[Step] = Field(description="the tool calls, with the case's inputs, that give `corrected`")
    not_reviewed: list[str] = Field(description="answer keys this review has no rule for")

    @property
    def faults(self) -> list[Finding]:
        return [f for f in self.findings if f.is_fault]

    @property
    def notes(self) -> list[Finding]:
        return [f for f in self.findings if not f.is_fault]

    @property
    def verdict(self) -> str:
        return "faults found" if self.faults else "no faults found"

    def to_text(self) -> str:
        """The written review: faults, notes, and the corrected analysis with its working."""
        lines = [f"Review of {self.model or 'model'} on {self.case_id} ({self.arm}): {self.verdict}"]
        for title, items in (("Faults", self.faults), ("Notes", self.notes)):
            if items:
                lines.append(f"{title}:")
                lines += [f"  {i}. {f.kind.replace('_', ' ')}: {f.detail}" for i, f in enumerate(items, 1)]
        lines.append("Corrected analysis (every number from a tool, called with the case's inputs):")
        for step in self.working:
            args = ", ".join(f"{k}={_fmt(v)}" for k, v in step.arguments.items())
            lines.append(f"  {step.tool}({args})")
            shown = {k: v for k, v in step.output.items() if not isinstance(v, (dict, list))}
            lines.append("    -> " + ", ".join(f"{k}={_fmt(v)}" for k, v in shown.items()))
            lines += [f"       {v}" for v in step.output.get("violations") or [] if isinstance(v, str)]
        lines.append("  Answer: " + ", ".join(f"{k} = {_fmt(v)}" for k, v in self.corrected.items()))
        if self.not_reviewed:
            lines.append("Not reviewed (no rule for these keys): " + ", ".join(self.not_reviewed))
        return "\n".join(lines)


def _fmt(value: Any) -> str:
    if isinstance(value, float) and not isinstance(value, bool):
        return f"{value:.10g}"
    return str(value)


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value) if math.isfinite(value) else None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def true_arguments(case: BenchmarkTestCase, tool: str) -> dict[str, Any]:
    """The arguments of `tool` that the case's inputs and prompt imply."""
    args: dict[str, Any] = {}
    for arg, source in INPUTS[tool].items():
        args[arg] = source[1] if isinstance(source, tuple) else case.context_data[source]
    return args


def _call(tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
    out = TOOLS[tool][2](**arguments)
    return dict(out)


def _compare_input(tool: str, arg: str, observed: Any, true: Any, source: str = "the case gives") -> Finding | None:
    obs = _number(observed)
    tru = float(true)
    if obs is not None and math.isclose(obs, tru, **_SAME):
        return None
    if obs is None:
        how = "missing" if observed is None else "not a number"
    elif tru != 0 and math.isclose(obs, -tru, **_SAME):
        how = "sign flipped"
    elif math.isclose(obs, 100 * tru, **_SAME):
        how = "100 times the input (a percentage passed as a decimal)"
    elif tru != 0 and math.isclose(obs, tru / 100, **_SAME):
        how = "the input divided by 100"
    else:
        how = "differs"
    return Finding(kind="misread_input", key=f"{tool}.{arg}", observed=observed, expected=tru,
                   detail=f"{tool} argument {arg} was {_fmt(observed)}; {source} {_fmt(tru)} ({how}).")


def _bond_probes(case: BenchmarkTestCase, answer: float, correct: float) -> list[Finding]:
    """Named misreadings of the bond's terms that reproduce a wrong price within the case tolerance."""
    base = true_arguments(case, "price_bond")
    variants: dict[str, dict[str, Any]] = {
        "the coupons were semiannual (frequency 2), not annual": {"frequency": 2},
        "the coupons were quarterly (frequency 4), not annual": {"frequency": 4},
        "the coupon rate and the yield were swapped": {"coupon_rate": base["ytm"], "ytm": base["coupon_rate"]},
        "the maturity were one year shorter": {"years_to_maturity": base["years_to_maturity"] - 1},
        "the maturity were one year longer": {"years_to_maturity": base["years_to_maturity"] + 1},
        "the yield were taken equal to the coupon (a par price)": {"ytm": base["coupon_rate"]},
    }
    found = []
    for name, change in variants.items():
        try:
            price = float(_call("price_bond", {**base, **change})["clean_price"])
        except ValueError:
            continue  # a variant the engine rejects (e.g. no whole period left) explains nothing
        if math.isclose(price, correct, rel_tol=case.tolerance):
            continue  # indistinguishable from the right answer for this bond
        if math.isclose(answer, price, rel_tol=case.tolerance):
            found.append(Finding(kind="consistent_with", key="bond_price", observed=answer, expected=price,
                                 detail=f"the answer {_fmt(answer)} matches the price if {name} "
                                        f"({_fmt(price)}); this shows the misreading would give it, not "
                                        "that the model made it."))
    return found


def _matches(answer: Any, expected: Any, tolerance: float) -> bool:
    if isinstance(expected, bool):
        return answer is expected
    value = _number(answer)
    return value is not None and math.isclose(value, float(expected), rel_tol=tolerance)


def review_record(case: BenchmarkTestCase, record: dict[str, Any]) -> ReviewReport:
    """Review one stored result record against its case. Raises ValueError for an unsupported track,
    a record of another question (its ``case_hash`` differs), or an answer key the engines disagree with."""
    if case.track not in SUPPORTED_TRACKS:
        raise ValueError(f"track {case.track} is not covered yet; supported: {', '.join(SUPPORTED_TRACKS)}")
    if record.get("case_hash") not in (None, case_content_hash(case)):
        raise ValueError(f"record for {record.get('case')} answers a different question (case_hash differs)")

    keys = list(case.expected_values)
    reviewed = [k for k in keys if k in ANSWERS]
    tools_needed = list(dict.fromkeys(ANSWERS[k][0] for k in reviewed))
    working = [Step(tool=t, arguments=true_arguments(case, t), output=_call(t, true_arguments(case, t)))
               for t in tools_needed]
    outputs = {s.tool: s.output for s in working}
    corrected = {k: ANSWERS[k][1](outputs[ANSWERS[k][0]]) for k in reviewed}
    for k, value in corrected.items():
        if not _matches(value, case.expected_values[k], case.tolerance):
            raise ValueError(f"{case.case_id}: the engines give {k} = {value!r} but the case expects "
                             f"{case.expected_values[k]!r}; check the answer key before reviewing")

    findings: list[Finding] = []
    outcome = classify_outcome(record)
    if outcome != "answered":
        findings.append(Finding(kind="no_answer", detail=f"the run ended without an answer ({outcome}: {record['raw'][:60].strip()})."))

    # Tool calls: inputs read, repeated calls, rejected calls.
    calls: list[dict[str, Any]] = record.get("tool_calls") or []
    seen: dict[tuple[str, str, str], Finding] = {}
    for call in calls:
        tool = call.get("name", "")
        args = call.get("arguments") or {}
        if "error" in call:
            findings.append(Finding(kind="tool_error", key=tool, detail=f"{tool} rejected a call: {call['error']}"))
        if tool not in INPUTS:
            continue
        for arg, true in true_arguments(case, tool).items():
            stated = isinstance(INPUTS[tool][arg], tuple)  # a convention the prompt states, not an input
            f = _compare_input(tool, arg, args.get(arg), true, "the prompt states" if stated else "the case gives")
            if f is not None:
                seen.setdefault((tool, arg, repr(args.get(arg))), f)
    counts = Counter(f"{c.get('name')}|{sorted((c.get('arguments') or {}).items())!r}" for c in calls)
    for (tool, arg, _), f in seen.items():
        n = sum(1 for c in calls if c.get("name") == tool and repr((c.get("arguments") or {}).get(arg)) == repr(f.observed))
        if n > 1:
            f.detail = f.detail[:-1] + f" in {n} calls."
        findings.append(f)
    for signature, n in counts.items():
        if n > 1:
            findings.append(Finding(kind="repeated_call", key=signature.split("|")[0], observed=n,
                                    detail=f"{signature.split('|')[0]} was called {n} times with identical arguments."))

    # The answer: against the recomputed value, and against the model's own tool output.
    parsed = record.get("parsed")
    if isinstance(parsed, dict):
        for k in keys:
            if k not in parsed:
                findings.append(Finding(kind="missing_key", key=k, detail=f"the answer has no {k}."))
                continue
            if k not in corrected:
                continue
            answer, right = parsed[k], corrected[k]
            if not _matches(answer, right, case.tolerance):
                findings.append(Finding(kind="wrong_value", key=k, observed=answer, expected=right,
                                        detail=f"{k} is {_fmt(answer)}; the tools give {_fmt(right)}."))
                value = _number(answer)
                if k == "bond_price" and value is not None:
                    findings += _bond_probes(case, value, float(right))
            own = _own_tool_value(k, calls)
            if own is None:
                continue
            if isinstance(own, bool):
                if answer is not own:
                    findings.append(Finding(kind="changed_after_tool", key=k, observed=answer, expected=own,
                                            detail=f"{k} is {answer}, but the model's own tool call returned {own}."))
            elif _number(answer) != own:
                kind: FindingKind = "transcription" if _matches(answer, own, case.tolerance) else "changed_after_tool"
                findings.append(Finding(kind=kind, key=k, observed=answer, expected=own,
                                        detail=f"{k} is {_fmt(answer)}; the model's own tool call returned "
                                               f"{own!r}" + (" (fewer digits, within the tolerance)." if kind == "transcription" else ".")))

    return ReviewReport(case_id=case.case_id, track=case.track, model=record.get("model"),
                        arm=record.get("arm", "no_tools"), outcome=outcome, findings=findings,
                        corrected=corrected, working=working, not_reviewed=[k for k in keys if k not in ANSWERS])


def _own_tool_value(key: str, calls: list[dict[str, Any]]) -> Any:
    """What the model's last successful call to the key's tool returns, recomputed from its arguments."""
    tool, read = ANSWERS[key]
    for call in reversed(calls):
        if call.get("name") == tool and "output" in call:
            try:
                return read(_call(tool, dict(call.get("arguments") or {})))
            except (TypeError, ValueError):
                return None
    return None


def review_results(results_dir: str | Path = "results") -> list[ReviewReport]:
    """Review every stored reply on a supported track in the current generated-case result files
    listed in ``results_dir/manifest.json``. The cases are regenerated from each file's seed and size,
    and every record is matched to its question by content hash."""
    root = Path(results_dir)
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    reports: list[ReviewReport] = []
    indexes: dict[tuple[int, int], dict[str, BenchmarkTestCase]] = {}
    for entry in manifest["files"]:
        if entry.get("status") != "current" or entry.get("case_set") != "generated":
            continue
        size = (int(entry["seed"]), int(entry["per_track"]))
        if size not in indexes:
            indexes[size] = case_index(generate_cases(*size))
        path = root.parent / entry["path"] if not Path(entry["path"]).is_absolute() else Path(entry["path"])
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            record = json.loads(line)
            record.setdefault("arm", entry.get("arm", "no_tools"))
            case = indexes[size][record["case"]]
            if case.track in SUPPORTED_TRACKS:
                reports.append(review_record(case, record))
    return reports
