# Sales variances (`core/variances.py`)

Added 2026-12-22. Tests: `tests/reference/test_variances_reference.py` (10 tests); running it as a script
prints the figures below. Conventions are in the module docstring: positive favourable; variances valued
at the standard margin (budget price minus the standard cost passed: variable cost for contribution, full
cost for profit, zero for revenue); inputs read as exact decimals and every variance computed in exact
rational arithmetic, then reported as the nearest float.

| Check | Reference | Measured | Status |
| :--- | :--- | :--- | :--- |
| Timekeeper Ltd.: three products, budget market 20,000 and actual 30,000 units | Currie (2024), CPA Ireland: price 750 U, 1,250 F, 2,500 U (2,000 U); volume 2,000 U, 1,500 F, 10,000 F (9,500 F); mix 6,000 U, 3,000 U, 5,000 F (4,000 U); weighted average contribution 27; quantity 13,500 F; market share 40,500 U; market size 54,000 F | every figure equal | pass |
| the same example's conclusion | it calls the market size variance "€10,000 favourable" | 54,000 F, as the article computes earlier; 10,000 is the market's growth in units, so the conclusion's figure is a slip in the source | engine right, source wrong |
| 300 seeded cases (1 to 8 products, zero budget or actual units, margins of either sign, market sizes) | the definitions written again in the test in exact rationals | price + volume = actual − budget margin, mix + quantity = volume and share + size = quantity with no residue; every engine figure is the nearest float to the exact value | pass |
| valued at standard revenue | volume variance from the definition with zero cost | equal | pass |

Five deliberate mutations (mix measured in the actual instead of the budget mix, an unweighted average
margin, the price variance on budget units, market share against the budget market, the volume variance at
actual prices) each make a test fail.

Not covered: cost variances (materials, labour, overheads, their mix and yield), planning and operational
variances, and judgement about causes (a market-share loss to a competitor's price cut needs market data).

Reference: Currie, J. (2024), "Advanced Sales and Marketing Variances", CPA Ireland, on behalf of the CPA
Examinations Team for Professional Level Performance Management, February 2024 (cpaireland.ie, read
2026-12-22; PDF text layer). The tutorial uses its own illustrative figures, not the article's.
