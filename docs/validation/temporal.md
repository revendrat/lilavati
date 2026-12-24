# Point-in-time data and look-ahead (`core/temporal.py`)

Added 2026-12-25. Tests: `tests/test_look_ahead.py` (10 tests), `tests/test_temporal.py` (2) and the TPI tests
in `tests/test_bench.py`. Status: **not reference-checked**. The store and the look-ahead check are lookup
rules with no published numerical reference; they are tested on a small synthetic corpus written to exercise
each rule, and the definitions are stated below.

**Definitions.** A figure is identified by company, metric and period end (valid time). Each filing of it is a
vintage with a filing date (system time). The value public on a date d is the latest vintage filed on or before
d (a filing on d counts as public). `detect_look_ahead` compares each value used, in base units (value × scale)
within float rounding (relative 1e-12), with the vintages:

| Status | Meaning | Look-ahead? |
| :--- | :--- | :---: |
| known | equals the value public on the date | no |
| superseded | equals an older vintage replaced before the date (stale) | no |
| later_vintage | equals a restatement filed after the date, while another value was public | yes |
| not_yet_filed | equals a value first filed after the date | yes |
| unmatched | equals no vintage (a misread or an estimate) | no |
| not_in_store | the store holds no vintage of the figure; nothing can be judged | not counted |

The value purity index is the share of checked values (all but not_in_store) that are not look-ahead; `None`
when nothing could be checked.

| Check | Reference | Measured | Status |
| :--- | :--- | :--- | :--- |
| each status on a corpus with a restatement (100 filed 2024-11-01, 95 on 2024-11-20), a later quarter and an unchanged restatement | the definitions above | every status as defined; purity 0.5 for 2 leaks in 4 checked values | pass |
| the cutoff day | a filing on the date is public | the restatement is known on 2024-11-20 and later_vintage on 2024-11-19 | pass |
| a false filing date | an agent uses the restated 95 and cites the original 10-Q's date | the TPI from reported dates is 1.0; the value check reports later_vintage | pass |
| scale | 95 with scale 1e6 equals 95,000,000 with scale 1; 95,000,001 does not | as stated | pass |
| store round trip | value, scale, filing type and page come back as stored | **fixed** (2026-12-25): the store dropped the scale (100 in millions came back as 100 with scale 1) and the filing type; older database files gain the new columns | fixed |
| benchmark TPI cutoffs | each fact against its own case's cutoff | **fixed** (2026-12-25): the runner checked every fact against the latest cutoff of all cases (2024-11-08), so a fact for the 2024-08-31 case filed on 2024-11-08 counted as clean; the new test fails on the old code | fixed |

Six deliberate mutations (a filing on the cutoff day treated as later; the later vintage checked before the
public one; superseded counted as look-ahead; the scale not stored; a relative tolerance of 1e-6; the latest
cutoff for every fact) each make a test fail.

Not covered: the benchmark's TPI still reads the filing dates agents report; the value check enters the
benchmark with the poisoned-corpus track (roadmap 7.15), which needs cases with stored vintages and model runs.
With no facts the TPI is 1.0 (nothing to penalise), which a run with no citations should report separately.
No real restatement data set has been loaded yet (SEC amendments, ALFRED vintages).
