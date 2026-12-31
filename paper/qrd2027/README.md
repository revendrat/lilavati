# QRD 2027 full paper

LaTeX source of the full paper submitted to QRD 2027 (Conference on Quant, Risk & Data, IIT Bombay,
4–6 March 2027; full papers due 31 December 2026). It merges the two working papers in
`docs/papers/` (the framework and the benchmark) into one paper.

Build (needs TeX Live with XeLaTeX, fontspec, biblatex-apa and biber, and the Times New Roman font
installed, as on macOS and Windows; the text is set in Times New Roman, mathematics in Times via
`mathptmx`, code in Latin Modern Mono):

```bash
cd paper/qrd2027
latexmk main.tex             # XeLaTeX (latexmkrc); writes main.pdf
latexmk -c                   # removes the auxiliary files
```

Every number in `main.tex` comes from `results/ANALYSIS.md` (`scripts/analyse_results.py`),
`results/paper_statistics.json` (`scripts/paper_statistics.py`), `results/paper_sensitivity.json`,
`results/fault_injection/summary.json` (injected errors and the coverage map), `results/v2/statistics.json`
(the Python comparison) or the script or validation page named
next to it. Re-run `uv run python scripts/paper_statistics.py --check` and
`uv run python scripts/analyse_results.py --check` before each revision. Items still to confirm are
marked with `\verifyflag{...}` (red in the PDF) and `% VERIFY` in `references.bib`; none remain in the
revised version of 1 January 2027.

Submission (from the conference site): abstract of at most 300 words (count it after each edit), 3-6 keywords,
manuscript as a PDF of at most 20 MB, a generative-AI disclosure, and the GitHub URL with replication
instructions (Appendix C). The version submitted on 31 December 2026 is `main.pdf` at commit `e600d03`; this
folder holds the revised version of 1 January 2027, redrafted throughout.
