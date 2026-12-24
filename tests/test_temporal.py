from datetime import date

from lilavati.core.provenance import CitationRef, SourcedValue
from lilavati.core.temporal import BiTemporalWarehouse


def test_bitemporal_lookahead_isolation() -> None:
    warehouse = BiTemporalWarehouse(db_path=":memory:")

    # Initial filing filed on Nov 01, 2024 for Q3 ending Sept 30, 2024
    initial_citation = CitationRef(
        doc_hash="a" * 64,
        filing_type="10-Q",
        filing_date=date(2024, 11, 1),
        period_end=date(2024, 9, 30),
        page=15,
        table_id="income_statement",
        xbrl_tag="us-gaap:Revenues",
        raw_snippet="$100M reported in 10-Q",
    )
    initial_fact = SourcedValue(value=100.0, unit="USD", scale=1_000_000, citation=initial_citation)
    warehouse.store_fact("ACME", "revenue", initial_fact, is_restatement=False)

    # Restatement filed on Nov 20, 2024 for the same period (Revenue lowered to $95M)
    restatement_citation = CitationRef(
        doc_hash="b" * 64,
        filing_type="10-Q/A",
        filing_date=date(2024, 11, 20),
        period_end=date(2024, 9, 30),
        page=4,
        table_id="restatement_note",
        xbrl_tag="us-gaap:Revenues",
        raw_snippet="$95M restated in 10-Q/A",
    )
    restatement_fact = SourcedValue(
        value=95.0, unit="USD", scale=1_000_000, citation=restatement_citation
    )
    warehouse.store_fact("ACME", "revenue", restatement_fact, is_restatement=True)

    # 1. As of Oct 15, 2024 (before initial filing): Must return None!
    res_before_filing = warehouse.query_as_of(
        "ACME", "revenue", valid_date=date(2024, 9, 30), as_of_date=date(2024, 10, 15)
    )
    assert res_before_filing is None

    # 2. As of Nov 10, 2024 (after initial filing, before restatement): Must return $100M!
    res_between = warehouse.query_as_of(
        "ACME", "revenue", valid_date=date(2024, 9, 30), as_of_date=date(2024, 11, 10)
    )
    assert res_between is not None
    assert res_between.value == 100.0
    assert res_between.citation.doc_hash == "a" * 64

    # 3. As of Nov 25, 2024 (after restatement): Must return $95M!
    res_after_restatement = warehouse.query_as_of(
        "ACME", "revenue", valid_date=date(2024, 9, 30), as_of_date=date(2024, 11, 25)
    )
    assert res_after_restatement is not None
    assert res_after_restatement.value == 95.0
    assert res_after_restatement.citation.doc_hash == "b" * 64

    warehouse.close()


def test_query_keeps_scale_and_filing_type() -> None:
    """A stored value comes back with its scale and filing type (once returned as scale 1 and 'PIT-Filing')."""
    warehouse = BiTemporalWarehouse()
    cit = CitationRef(doc_hash="c" * 64, filing_type="10-K", filing_date=date(2025, 2, 1),
                      period_end=date(2024, 12, 31), page=40, xbrl_tag="us-gaap:Revenues", raw_snippet="$120M")
    warehouse.store_fact("ACME", "revenue", SourcedValue(value=120.0, unit="USD", scale=1_000_000, citation=cit))
    got = warehouse.query_as_of("ACME", "revenue", valid_date=date(2024, 12, 31), as_of_date=date(2025, 2, 1))
    assert got is not None
    assert (got.value, got.scale, got.citation.filing_type) == (120.0, 1_000_000, "10-K")
    warehouse.close()
