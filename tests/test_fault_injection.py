"""The injected-error study: its stored summary is current, and its corruptions are what they say."""

from __future__ import annotations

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


def test_stored_summary_is_current() -> None:
    _, summary = study.run()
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
    rows, summary = study.run()
    assert all(r["map_agrees"] for r in rows)
    m = summary["coverage_map"]
    assert m["never_checked"] + m["located"] + m["checked_not_located"] == m["figures"]


def test_the_coverage_map_separates_figures_by_their_coefficients() -> None:
    ids = {"a": {"x": 1.0, "y": -1.0, "z": -2.0}, "b": {"x": 1.0, "y": 3.0}}
    # x and y are in the same two identities, but in different proportions, so an error tells them apart
    assert study.coverage_map(["x", "y", "z", "free"], ids) == {"x": ["x"], "y": ["y"], "z": ["z"], "free": []}
    assert study.coverage_map(["p", "q"], {"a": {"p": 1.0, "q": -2.0}}) == {"p": ["p", "q"], "q": ["p", "q"]}
