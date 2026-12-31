"""The injected-error study: its stored summary is current, and its corruptions are what they say."""

from __future__ import annotations

import functools
import importlib.util
import json
import random
from pathlib import Path
from typing import Any

import pytest

SPEC = importlib.util.spec_from_file_location("run_fault_injection", Path("scripts/run_fault_injection.py"))
assert SPEC and SPEC.loader
study: Any = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(study)
study_run = functools.cache(study.run)  # deterministic: one run serves every test


def test_stored_summary_is_current() -> None:
    _, summary = study_run()
    assert json.loads((study.OUT / "summary.json").read_text()) == json.loads(json.dumps(summary))


@pytest.mark.parametrize(("kind", "expected"), [("prior_year", 90.0), ("sign", 1234.0), ("scale", -1234000.0)])
def test_corruptions(kind: str, expected: float) -> None:
    assert study.corrupt(kind, -1234.0, 90.0, random.Random(0)) == expected


def test_digit_errors_keep_the_sign_and_change_the_value() -> None:
    for seed in range(50):
        for kind in ("digit", "transpose"):
            bad = study.corrupt(kind, -1234.0, None, random.Random(seed))
            assert bad != -1234.0 and bad <= 0


def test_the_next_column_is_read_with_its_sign() -> None:
    assert study.next_column("Investing activities (139,500 ) (72,599 )", -139500.0) == -72599.0
    assert study.next_column("Total 5", 5.0) is None


def test_the_coverage_map_predicts_every_diagnosis() -> None:
    rows, summary = study_run()
    assert all(r["map_agrees"] for r in rows)
    m = summary["coverage_map"]
    assert m["never_checked"] + m["located"] + m["checked_not_located"] == m["figures"]


def test_the_coverage_map_separates_figures_by_their_coefficients() -> None:
    ids = {"a": {"x": 1.0, "y": -1.0, "z": -2.0}, "b": {"x": 1.0, "y": 3.0}}
    # x and y are in the same two identities, but in different proportions, so an error tells them apart
    assert study.coverage_map(["x", "y", "z", "free"], ids) == {"x": ["x"], "y": ["y"], "z": ["z"], "free": []}
    assert study.coverage_map(["p", "q"], {"a": {"p": 1.0, "q": -2.0}}) == {"p": ["p", "q"], "q": ["p", "q"]}


def test_two_errors_agree_with_the_solver() -> None:
    rows, summary = study_run()
    truths = {t: d["truth"] for t, d in study.load().items()}
    two = summary["two_errors"]
    assert two["pairs"] == two["detected"] + two["missed_both_never_checked"] + two["missed_errors_cancel"]
    pairs = [(a, b) for i, a in enumerate(rows) for b in rows[i + 1:]
             if a["ticker"] == b["ticker"] and a["figure"] != b["figure"]]
    assert len(pairs) == two["pairs"]

    def figures(a: Any, b: Any) -> dict[str, float]:
        return {**truths[a["ticker"]], a["figure"]: a["injected"], b["figure"]: b["injected"]}

    ids = {t: study.applicable_identities(x) for t, x in truths.items()}
    missed = [(a, b) for a, b in pairs if not study.breaks(ids[a["ticker"]], figures(a, b))]
    assert len(missed) == two["pairs"] - two["detected"]
    for a, b in missed:
        assert study.diagnose_identities(figures(a, b)).consistent
    for a, b in random.Random(0).sample([p for p in pairs if p not in missed], 40):
        assert not study.diagnose_identities(figures(a, b)).consistent


def test_a_wrong_scale_throughout_is_never_detected_but_in_one_figure_it_is() -> None:
    _, summary = study_run()
    assert len(summary["wrong_scale_detected"]) == 5 and not any(summary["wrong_scale_detected"].values())
    assert summary["by_type"]["scale"]["detected"] == 56
