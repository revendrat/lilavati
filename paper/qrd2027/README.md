# QRD 2027 full paper

LaTeX source of the full paper submitted to QRD 2027 (Conference on Quant, Risk & Data, IIT Bombay,
4–6 March 2027; full papers due 20 December 2026). It merges the two working papers in
`docs/papers/` (the framework and the benchmark) into one paper.

Build (needs TeX Live with biblatex-apa and biber):

```bash
cd paper/qrd2027
latexmk -pdf main.tex        # writes main.pdf
latexmk -c                   # removes the auxiliary files
```

Every number in `main.tex` comes from `results/ANALYSIS.md` (`scripts/analyse_results.py`),
`results/paper_statistics.json` (`scripts/paper_statistics.py`) or the script or validation page named
next to it. Re-run `uv run python scripts/paper_statistics.py --check` and
`uv run python scripts/analyse_results.py --check` before each revision. Items still to confirm are
marked `[VERIFY: ...]` in red in the PDF and `% VERIFY` in `references.bib`.
