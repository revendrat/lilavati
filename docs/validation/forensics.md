# Validation: forensic scores (`agents/forensics.py`)

Audited 2026-11-19; revised 2026-12-10 (cut-off rounding, input validation, a comparison in exact
arithmetic). Tests: `tests/test_beneish.py`, `tests/reference/test_forensics_reference.py`.

The tolerances below are the worst errors measured on 10 December 2026 over the test cases. They are
not bounds derived for all inputs. Two kinds of reference are used:

- **Hand-computed cases** from the published coefficients, with the arithmetic shown next to each
  expected value in the test.
- **Exact arithmetic.** Both formulas evaluated with Python's `fractions.Fraction` on the exact binary
  value of every input, with the coefficients as printed in the papers, written in the test
  independently of the engine's code, on 2,000 seeded random firms per score (seed 20261210).
  `uv run python tests/reference/test_forensics_reference.py` prints the figures quoted here; the test
  asserts bounds about ten times larger, and fails if a verdict differs from the exact one.

No worked example from either paper is reproduced; the checks are against the published formulas.

## `calculate_beneish_m_score`

Conventions: Beneish (1999), *Financial Analysts Journal* 55(5), eight-variable model:
M = −4.84 + 0.920 DSRI + 0.528 GMI + 0.404 AQI + 0.892 SGI + 0.115 DEPI − 0.172 SGAI + 4.679 TATA
− 0.327 LVGI. Amounts in one currency unit; suffix `_t` is the current year, `_t_minus_1` the prior
year. TATA is the cash-flow simplification (net income − CFO) / total assets, not the paper's
balance-sheet accruals. A firm is flagged when M > −1.78; a score within a relative 1e-12 of −1.78
counts as equal to it and is not flagged.

| Check | Reference | Tolerance achieved | Status |
| :--- | :--- | :--- | :--- |
| All indices 1 and TATA 0 ⇒ M = −4.84 + 0.920 + 0.528 + 0.404 + 0.892 + 0.115 − 0.172 − 0.327 = −2.480 | Beneish (1999) coefficients, hand-computed | 1.8e-17 abs | **fixed** (2026-11-19): TATA 4.037 → 4.679, LVGI +0.0327 → −0.327 |
| TATA 0.1 raises M by 4.679 · 0.1 = 0.4679 | Beneish (1999) | 2.4e-16 abs | pass |
| Eight indices and M, 2,000 random firms | published formula in exact arithmetic | indices 1.1e-15 rel; M 3.0e-16 of (4.84 + Σ \|coefficient · index\|), 8.4e-14 abs (indices reach a few hundred: AQI when 1 − (CA + PP&E)/TA is small); 0 of 2,000 verdicts differ | pass |
| M exactly at the cut-off: DSRI 1.354, TATA 0.08 ⇒ −2.480 + 0.32568 + 0.37432 = −1.78 | Beneish (1999), hand-computed | float gives −1.7799999999999998 (2.0e-16 abs) | **fixed**: flagged as a likely manipulator; now equal to the cut-off within a relative 1e-12 |
| M = −1.775321 (TATA 0.081) | Beneish (1999) | n/a | pass (flagged) |
| NaN or infinite input (each of the 22) | n/a | `ValueError` naming the input | **fixed**: M was NaN, and NaN > −1.78 is false, so the firm was reported "LOW RISK" |
| Revenue or total assets (either year), prior-year receivables or SG&A, or PP&E + depreciation (either year) zero or negative | n/a | `ValueError` naming the input | **fixed**: zero raised a bare `ZeroDivisionError`; a negative revenue gave a number |
| TATA definition | Beneish (1999) | n/a | documented: (NI − CFO)/TA simplification, not the balance-sheet accruals definition |
| GMI, AQI, DEPI and LVGI when their ratio is undefined (zero gross margin this year; zero AQI denominator last year; zero depreciation this year; zero leverage last year) | n/a | `neutralised_indices` names each index set to 1.0 with the reason, in the result, the risk assessment and the MCP tool (`tests/test_beneish.py`, `tests/test_mcp_committee.py`; the tests fail on the code before 2026-12-24) | **partly fixed** (2026-12-24): reported, no longer silent. Open: whether Beneish (1999) sets such indices to 1 or excludes the firms; the paper (Financial Analysts Journal 55(5), doi:10.2469/faj.v55.n5.2296) is members-only at CFA Institute and could not be read, so neutralising is kept and disclosed |

## `calculate_altman_z_score`

Conventions: Altman (1968), *Journal of Finance* 23(4): Z = 1.2 X1 + 1.4 X2 + 3.3 X3 + 0.6 X4 +
0.999 X5, ratios as decimals (X1 working capital, X2 retained earnings, X3 EBIT and X5 sales over
total assets; X4 market value of equity over total liabilities). Zones: below 1.81 distress, above
2.99 safe, grey between with both edges included; a score within a relative 1e-12 of an edge counts
as at it.

| Check | Reference | Tolerance achieved | Status |
| :--- | :--- | :--- | :--- |
| X = (0.1, 0.2, 0.1, 1.5, 1.2) ⇒ 0.12 + 0.28 + 0.33 + 0.90 + 1.1988 = 2.8288 (grey) | Altman (1968) coefficients, hand-computed | 2.4e-16 abs | pass |
| X4 ≈ 0, X5 = 0.5 ⇒ 1.2295 (distress); safe case | Altman (1968), hand-computed | 1.0e-12 abs (the case's market equity of 1e-9 puts X4 at 1.7e-12, not 0) | pass |
| Z, 2,000 random firms | published formula in exact arithmetic | 3.1e-15 abs; 0 of 2,000 zones differ | pass |
| Z exactly 1.81: X = (−0.099, 0.2, 0.1, 0.2, 1.2) | Altman (1968), hand-computed | float gives 1.8099999999999998 (1.7e-16 abs) | **fixed**: classed "Distress"; now grey |
| Z exactly 2.99; Z = 1.8088 and 2.991 just outside | Altman (1968), hand-computed | 2.1e-16 abs at 2.99 | pass (grey, distress, safe) |
| Zero total assets or liabilities | n/a | `ValueError` naming the input | **fixed** (2026-11-19): previously raised `ZeroDivisionError` |
| NaN or infinite input; non-positive total assets, total liabilities, sales or market value of equity | n/a | `ValueError` naming the input | **fixed** (2026-11-19): a NaN score used to be classed "Safe" and negative totals gave a number |

## On real 10-Ks

**2026-11-24, `FinancialResearchAgent`, all inputs from the filing.** Apple FY2026
M = −2.52, Microsoft −2.64, Walmart −2.72; Nvidia FY2026 M = −1.15, above the −1.78 threshold. For
Nvidia the sales growth index (SGI = 215,938 / 130,497 = 1.65, weighted 0.892) contributes most,
with the asset quality index (1.52) and accruals (TATA 0.084). Beneish (1999) models rapid growth as
pressure to manipulate, so fast-growing companies can exceed the threshold without manipulation.
The screen is computed correctly; read a flag together with the indices behind it. Test:
`tests/test_advanced_agents.py::test_research_flags_high_growth_through_beneish`.

**Open.** Whether to neutralise or refuse the four undefined indices (now reported, see above); the TATA simplification; fast-growing firms flagged
through SGI. The rule-based committee that combines these scores is described in
[agents](../agents.md).
