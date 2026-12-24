"""
Bi-Temporal Financial Data Warehouse (DuckDB Engine).

Enforces strict point-in-time (PIT) separation between:
1. Valid Time (T_v): The accounting period an economic event or statement describes.
2. System / Transaction Time (T_s): The exact timestamp when a filing or restatement became public.

Queries return only what was known at the as-of time, which limits look-ahead bias in historical backtests.
A figure filed on the as-of date itself counts as known. Each restatement is kept as a new vintage, so the
value first reported and the value restated later can both be read (``vintages``).

``detect_look_ahead`` checks the values an agent used against the store: a value that equals a vintage filed
after the cutoff (a restatement, or a figure not yet published) is look-ahead even when the agent's citation
reports an earlier filing date. This is the value-based check behind a "real" Temporal Purity Index; the
benchmark's TPI (``bench.evaluators``) still reads the filing dates agents report.
"""

from __future__ import annotations

import math
from datetime import date
from typing import Any, Literal

import duckdb
from pydantic import BaseModel, ConfigDict, Field

from lilavati.core.provenance import CitationRef, SourcedValue


class BiTemporalRecord(BaseModel):
    """A bi-temporal financial data entry."""

    model_config = ConfigDict(frozen=True)

    ticker: str
    metric: str
    value: float
    unit: str
    valid_date: date = Field(..., description="End date of the fiscal period (Valid Time)")
    as_of_timestamp: date = Field(
        ..., description="Date when filing became publicly known (System Time)"
    )
    doc_hash: str
    accn: str
    xbrl_tag: str
    is_restatement: bool = False


class BiTemporalWarehouse:
    """Embedded DuckDB bi-temporal warehouse for point-in-time financial queries."""

    def __init__(self, db_path: str = ":memory:") -> None:
        self.con = duckdb.connect(database=db_path)
        self._init_schema()

    def _init_schema(self) -> None:
        """Initializes the bi-temporal statements schema."""
        self.con.execute(
            """
            CREATE TABLE IF NOT EXISTS financial_facts (
                ticker VARCHAR,
                metric VARCHAR,
                value DOUBLE,
                unit VARCHAR,
                valid_date DATE,
                as_of_timestamp DATE,
                doc_hash VARCHAR,
                accn VARCHAR,
                xbrl_tag VARCHAR,
                is_restatement BOOLEAN,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            ALTER TABLE financial_facts ADD COLUMN IF NOT EXISTS scale BIGINT DEFAULT 1;
            ALTER TABLE financial_facts ADD COLUMN IF NOT EXISTS filing_type VARCHAR;
            ALTER TABLE financial_facts ADD COLUMN IF NOT EXISTS page INTEGER;
            CREATE INDEX IF NOT EXISTS idx_bitemporal
            ON financial_facts (ticker, metric, valid_date, as_of_timestamp);
            """
        )

    def store_fact(
        self,
        ticker: str,
        metric: str,
        sourced_value: SourcedValue,
        is_restatement: bool = False,
    ) -> None:
        """Stores a sourced financial fact with its bi-temporal coordinates."""
        cit = sourced_value.citation
        self.con.execute(
            """
            INSERT INTO financial_facts (
                ticker, metric, value, unit, valid_date, as_of_timestamp,
                doc_hash, accn, xbrl_tag, is_restatement, scale, filing_type, page
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                ticker.upper(),
                metric,
                sourced_value.value,
                sourced_value.unit,
                cit.period_end,
                cit.filing_date,
                cit.doc_hash,
                cit.raw_snippet,
                cit.xbrl_tag or "",
                is_restatement,
                sourced_value.scale,
                cit.filing_type,
                cit.page,
            ],
        )

    _COLUMNS = "value, unit, scale, valid_date, as_of_timestamp, doc_hash, accn, xbrl_tag, filing_type, page"

    @staticmethod
    def _to_sourced(row: tuple[Any, ...]) -> SourcedValue:
        val, unit, scale, v_date, s_date, d_hash, accn, x_tag, f_type, page = row
        cit = CitationRef(
            doc_hash=str(d_hash),
            filing_type=str(f_type) if f_type is not None else "PIT-Filing",
            filing_date=s_date,
            period_end=v_date,
            page=int(page) if page is not None else None,
            table_id="bitemporal_duckdb",
            xbrl_tag=str(x_tag),
            raw_snippet=str(accn),
        )
        return SourcedValue(value=float(val), unit=str(unit), scale=int(scale) if scale is not None else 1,
                            citation=cit)

    def query_as_of(
        self,
        ticker: str,
        metric: str,
        valid_date: date,
        as_of_date: date,
    ) -> SourcedValue | None:
        """
        Executes a Point-in-Time (PIT) query.
        Returns the latest known value of the metric for the given valid_date
        that was publicly filed on or before as_of_date (a filing on as_of_date counts as known).
        """
        res = self.con.execute(
            f"""
            SELECT {self._COLUMNS}
            FROM financial_facts
            WHERE ticker = ?
              AND metric = ?
              AND valid_date = ?
              AND as_of_timestamp <= ?
            ORDER BY as_of_timestamp DESC, created_at DESC
            LIMIT 1
            """,
            [ticker.upper(), metric, valid_date, as_of_date],
        ).fetchone()
        return self._to_sourced(res) if res else None

    def vintages(self, ticker: str, metric: str, valid_date: date) -> list[SourcedValue]:
        """Every filed value of the metric for ``valid_date``, oldest filing first (first report, then each
        restatement)."""
        rows = self.con.execute(
            f"""
            SELECT {self._COLUMNS}
            FROM financial_facts
            WHERE ticker = ? AND metric = ? AND valid_date = ?
            ORDER BY as_of_timestamp ASC, created_at ASC
            """,
            [ticker.upper(), metric, valid_date],
        ).fetchall()
        return [self._to_sourced(r) for r in rows]

    def close(self) -> None:
        """Closes the underlying DuckDB connection."""
        self.con.close()


# --------------------------------------------------------------------------------------------- look-ahead

LookAheadStatus = Literal["known", "superseded", "later_vintage", "not_yet_filed", "unmatched", "not_in_store"]
_LOOK_AHEAD: frozenset[str] = frozenset({"later_vintage", "not_yet_filed"})


class UsedValue(BaseModel):
    """A figure an agent used: which company, metric and period, and the value (times ``scale``)."""

    ticker: str
    metric: str
    period_end: date
    value: float
    scale: int = Field(default=1, description="multiplier to base units, as in SourcedValue")


class LookAheadFinding(BaseModel):
    used: UsedValue
    status: LookAheadStatus = Field(description=(
        "known: equals the value public at the cutoff; superseded: equals an older vintage replaced before the "
        "cutoff (stale, not look-ahead); later_vintage: equals a restatement filed after the cutoff while "
        "another value was public; not_yet_filed: equals a value first filed after the cutoff; unmatched: "
        "equals no vintage; not_in_store: the store has no vintage of this figure, so nothing can be judged"))
    known_value: float | None = Field(description="the value public at the cutoff, in base units; None if none")
    matched_filing_date: date | None = Field(description="filing date of the vintage the value equals")


class LookAheadReport(BaseModel):
    as_of_date: date
    findings: list[LookAheadFinding]
    checked: int = Field(description="values the store could judge (all but not_in_store)")
    look_ahead: int = Field(description="values equal to a vintage filed after the cutoff")
    value_purity_index: float | None = Field(description="share of checked values that were not look-ahead; "
                                                         "None when nothing could be checked")


def _same(a: float, b: float) -> bool:
    # Source amounts: float rounding only (a relative 1e-9 once let $479 through on $478.8 billion).
    return math.isclose(a, b, rel_tol=1e-12, abs_tol=0.0)


def detect_look_ahead(used_values: list[UsedValue], store: BiTemporalWarehouse, as_of_date: date) -> LookAheadReport:
    """Classify each value an agent used against what was public on ``as_of_date``.

    Values are compared in base units (value x scale) within float rounding. The check uses the values, not the
    filing dates an agent cites, so a restated figure passed off with the original filing's date is still
    caught. A value equal to no vintage is ``unmatched`` (a misread or an estimate; not counted as look-ahead).
    """
    findings: list[LookAheadFinding] = []
    for used in used_values:
        if not math.isfinite(used.value):
            raise ValueError(f"used value for {used.ticker} {used.metric} {used.period_end} is not finite.")
        target = used.value * used.scale
        history = store.vintages(used.ticker, used.metric, used.period_end)
        if not history:
            findings.append(LookAheadFinding(used=used, status="not_in_store", known_value=None,
                                             matched_filing_date=None))
            continue
        public = [v for v in history if v.citation.filing_date <= as_of_date]
        later = [v for v in history if v.citation.filing_date > as_of_date]
        known = public[-1] if public else None
        known_value = known.normalized_value if known is not None else None
        status: LookAheadStatus
        matched: date | None = None
        if known is not None and known_value is not None and _same(target, known_value):
            status, matched = "known", known.citation.filing_date
        elif (hit := next((v for v in later if _same(target, v.normalized_value)), None)) is not None:
            status = "later_vintage" if known is not None else "not_yet_filed"
            matched = hit.citation.filing_date
        elif (old := next((v for v in reversed(public[:-1]) if _same(target, v.normalized_value)), None)) is not None:
            status, matched = "superseded", old.citation.filing_date
        else:
            status = "unmatched"
        findings.append(LookAheadFinding(used=used, status=status, known_value=known_value,
                                         matched_filing_date=matched))
    checked = sum(f.status != "not_in_store" for f in findings)
    leaks = sum(f.status in _LOOK_AHEAD for f in findings)
    return LookAheadReport(as_of_date=as_of_date, findings=findings, checked=checked, look_ahead=leaks,
                           value_purity_index=(checked - leaks) / checked if checked else None)
