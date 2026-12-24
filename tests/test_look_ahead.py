"""Value-based look-ahead detection against a bi-temporal store (core/temporal.py), on a small poisoned corpus.

The corpus is synthetic (company names ACME, BETA and GAMMA are labels): ACME's revenue for the quarter to
2024-09-30 was first filed as 100 (millions) on 2024-11-01 and restated to 95 on 2024-11-20; its revenue for
the quarter to 2024-12-31 (120) was filed on 2025-02-01; BETA's figure was restated without a change in value.
"""

from __future__ import annotations

import math
from datetime import date

import duckdb
import pytest

from lilavati.bench.evaluators import BenchmarkEvaluator
from lilavati.core.provenance import CitationRef, SourcedValue
from lilavati.core.temporal import BiTemporalWarehouse, UsedValue, detect_look_ahead

Q3, Q4 = date(2024, 9, 30), date(2024, 12, 31)
M = 1_000_000


def _fact(value: float, filed: date, period: date, form: str = "10-Q") -> SourcedValue:
    cit = CitationRef(doc_hash=f"{filed.isoformat()}{form}".ljust(64, "0"), filing_type=form, filing_date=filed,
                      period_end=period, page=1, xbrl_tag="us-gaap:Revenues", raw_snippet=f"{value}")
    return SourcedValue(value=value, unit="USD", scale=M, citation=cit)


@pytest.fixture
def store():
    s = BiTemporalWarehouse()
    s.store_fact("ACME", "revenue", _fact(100.0, date(2024, 11, 1), Q3))
    s.store_fact("ACME", "revenue", _fact(95.0, date(2024, 11, 20), Q3, "10-Q/A"), is_restatement=True)
    s.store_fact("ACME", "revenue", _fact(120.0, date(2025, 2, 1), Q4, "10-K"))
    s.store_fact("BETA", "revenue", _fact(50.0, date(2024, 11, 5), Q3))
    s.store_fact("BETA", "revenue", _fact(50.0, date(2024, 12, 1), Q3, "10-Q/A"), is_restatement=True)
    yield s
    s.close()


def _used(ticker: str, period: date, value: float, scale: int = M) -> UsedValue:
    return UsedValue(ticker=ticker, metric="revenue", period_end=period, value=value, scale=scale)


def test_vintages_in_filing_order(store):
    v = store.vintages("acme", "revenue", Q3)
    assert [(x.value, x.citation.filing_date, x.citation.filing_type) for x in v] == [
        (100.0, date(2024, 11, 1), "10-Q"), (95.0, date(2024, 11, 20), "10-Q/A")]


def test_each_status_and_the_value_purity_index(store):
    report = detect_look_ahead([
        _used("ACME", Q3, 100.0),   # public on 2024-11-10
        _used("ACME", Q3, 95.0),    # the restatement of 2024-11-20
        _used("ACME", Q4, 120.0),   # filed 2025-02-01
        _used("ACME", Q4, 118.0),   # no vintage has it
        _used("GAMMA", Q3, 10.0),   # nothing stored
    ], store, date(2024, 11, 10))
    assert [f.status for f in report.findings] == ["known", "later_vintage", "not_yet_filed", "unmatched",
                                                   "not_in_store"]
    assert report.findings[1].known_value == 100.0 * M
    assert report.findings[1].matched_filing_date == date(2024, 11, 20)
    assert report.findings[2].known_value is None
    assert (report.checked, report.look_ahead, report.value_purity_index) == (4, 2, 0.5)


def test_after_the_restatement_the_original_is_superseded_not_look_ahead(store):
    report = detect_look_ahead([_used("ACME", Q3, 100.0), _used("ACME", Q3, 95.0)], store, date(2024, 11, 25))
    assert [f.status for f in report.findings] == ["superseded", "known"]
    assert report.findings[0].matched_filing_date == date(2024, 11, 1)
    assert report.value_purity_index == 1.0


def test_a_filing_on_the_cutoff_date_is_known(store):
    report = detect_look_ahead([_used("ACME", Q3, 95.0)], store, date(2024, 11, 20))
    assert report.findings[0].status == "known"
    day_before = detect_look_ahead([_used("ACME", Q3, 95.0)], store, date(2024, 11, 19))
    assert day_before.findings[0].status == "later_vintage"


def test_a_restatement_that_changes_nothing_is_not_look_ahead(store):
    report = detect_look_ahead([_used("BETA", Q3, 50.0)], store, date(2024, 11, 10))
    assert report.findings[0].status == "known"
    assert report.findings[0].matched_filing_date == date(2024, 11, 5)


def test_values_compare_in_base_units(store):
    report = detect_look_ahead([_used("ACME", Q3, 95_000_000.0, scale=1), _used("ACME", Q3, 95.0)], store,
                               date(2024, 11, 10))
    assert [f.status for f in report.findings] == ["later_vintage", "later_vintage"]
    # Float rounding only: 95,000,001 is another number.
    off = detect_look_ahead([_used("ACME", Q3, 95_000_001.0, scale=1)], store, date(2024, 11, 10))
    assert off.findings[0].status == "unmatched"


def test_a_false_filing_date_passes_the_reported_tpi_but_not_the_value_check(store):
    """An agent uses the restated 95 on 2024-11-10 and cites the original filing's date: the TPI computed from
    reported dates is 1.0; the values show the leak."""
    cutoff = date(2024, 11, 10)
    cited = _fact(95.0, date(2024, 11, 1), Q3)  # the 10-Q's date, but the restated value
    assert BenchmarkEvaluator.compute_temporal_purity_index([cited], cutoff) == 1.0
    report = detect_look_ahead([_used("ACME", Q3, cited.value, cited.scale)], store, cutoff)
    assert report.findings[0].status == "later_vintage"
    assert report.value_purity_index == 0.0


def test_nothing_checkable_gives_none(store):
    report = detect_look_ahead([_used("GAMMA", Q3, 1.0)], store, date(2024, 11, 10))
    assert (report.checked, report.value_purity_index) == (0, None)
    assert detect_look_ahead([], store, date(2024, 11, 10)).value_purity_index is None


def test_non_finite_used_value_raises(store):
    with pytest.raises(ValueError, match="not finite"):
        detect_look_ahead([_used("ACME", Q3, math.nan)], store, date(2024, 11, 10))


def test_older_database_files_gain_the_new_columns(tmp_path):
    path = str(tmp_path / "old.duckdb")
    con = duckdb.connect(path)
    con.execute("""CREATE TABLE financial_facts (ticker VARCHAR, metric VARCHAR, value DOUBLE, unit VARCHAR,
                   valid_date DATE, as_of_timestamp DATE, doc_hash VARCHAR, accn VARCHAR, xbrl_tag VARCHAR,
                   is_restatement BOOLEAN, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
    con.execute("INSERT INTO financial_facts (ticker, metric, value, unit, valid_date, as_of_timestamp, doc_hash, "
                "accn, xbrl_tag, is_restatement) VALUES ('ACME', 'revenue', 7.0, 'USD', DATE '2024-09-30', "
                "DATE '2024-11-01', '" + "d" * 64 + "', 'snippet', 'tag', false)")
    con.close()
    s = BiTemporalWarehouse(path)
    got = s.query_as_of("ACME", "revenue", Q3, date(2024, 12, 1))
    assert got is not None and (got.value, got.scale, got.citation.filing_type) == (7.0, 1, "PIT-Filing")
    s.close()
