# Corporate finance: XNPV and XIRR (`core/corporate_finance.py`)

Added 2026-12-19. Tests: `tests/reference/test_corporate_finance_reference.py` (18 tests); running it as a
script prints the figures below. Conventions are in the module docstring: cash flows on dates, the first
date the valuation date, time in days over 365 (Actual/365 Fixed, as Excel's XNPV and XIRR) unless another
day count is named, and an annual effective rate.

| Function | Check | Reference | Measured | Status |
| :--- | :--- | :--- | :--- | :--- |
| `xnpv` | Excel's worked example (five flows, 2008 to 2009, at 9%) | Microsoft, "XNPV function": $2,086.65 as printed | 2,086.6476, equal to the cent | pass |
| | 300 seeded random investments, rates −50% to 100% | the definition in 60-digit `decimal` on the exact binary inputs | worst error 3.3e-15 of the sum of the absolute discounted flows | pass |
| `xirr` | Excel's worked example | Microsoft, "XIRR function": 0.373362535, accurate within 0.000001 percent (1e-8) by Excel's statement | 0.37336253351883153; the exact root (60-digit bisection) is 0.37336253351883151…, so the engine is 1.9e-17 from it and Excel's printed value 1.5e-9 | pass |
| | 60 seeded random investments (one to three payments, then one to twelve receipts over up to 30 years) | exact root by bisection in 60-digit `decimal` | worst error 4.5e-16 (relative, or absolute below a rate of 1) | pass |
| | 100 seeded annual cash flows (flows 365 days apart, 2 to 15 years) | ordinary IRR: the positive root of the polynomial, by NumPy's companion-matrix eigenvalues (`np.roots`), a different method | worst difference 1.6e-15 | pass |
| | two sign changes, IRRs of exactly 10% and 20% (−100, 230, −132 a year apart; checked in `Fraction`) | exact roots | raises and names both rates; a bracket returns each to 1e-14 | pass |
| | two sign changes and no IRR (−100, 100, −100) | the quadratic has no real root | raises ("no rate") | pass |
| | a rate above the search range (10,000%) | — | raises; returned with a bracket | pass |
| | a root finder that stops off the root | the residual check | raises | pass |

Uniqueness comes from Descartes' rule of signs, which holds for sums of powers with real exponents: in
x = 1/(1 + r) XNPV is such a sum over the distinct dates, so one sign change in the date-ordered,
same-day-netted flows means exactly one rate above −100%. With more than one sign change the engine scans
rates from −99.9999% to 1,000,000% a year and raises if it finds more than one, rather than return an
arbitrary root as a spreadsheet's iteration from a guess can.

Five deliberate mutations (a 360-day year, the residual check removed, the first of several roots returned,
same-day flows not netted, zero flows counted as positive) each make a test fail.

Not covered: XIRR from a guess (the engine brackets instead), periodic NPV and IRR with a stated frequency,
modified IRR, and rates outside the search range without a bracket.

References: Microsoft, "XNPV function" and "XIRR function", Microsoft Support (support.microsoft.com, read
2026-12-19), the worked examples and the stated 365-day year and XIRR tolerance.
