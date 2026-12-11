# F3 retrieval-development benchmark

A small, transparent, reproducible benchmark for the F3 knowledge base. It measures **whether the
right official source passages are retrieved** and whether quotations and citations verify. It is
**not** the independent HEGEA ethical-assessment benchmark and says nothing about the correctness of
any ethical conclusion.

* `questions.json`: 40 questions (35 answerable, 4 with no source evidence, 1 source-coverage gap)
  covering every topic listed in F3 §14. Each expected passage is a `document_key` (plus an optional
  `clause_ref`) and a verbatim quote taken from the extracted text. Questions were checked manually
  against the extracted text, and page locations were checked against the original PDF.
* `evaluate.py`: the evaluator. It re-resolves every quote against the current extraction (and
  stops if one no longer resolves). It runs keyword, semantic and hybrid retrieval through the same
  functions as the API, using the runtime database role under RLS with global-content visibility. It
  computes hit@k, recall@k, MRR and nDCG@10, plus the evidence-state outcome. It also grid-searches the
  weak-similarity threshold, verifies the expected quotes, runs negative controls (altered quote,
  wrong page, nonexistent citation), verifies the quotes and locations of the top-3 hybrid results,
  and measures latency, embedding throughput and memory.

Run (dev database populated by `kb-bootstrap`, `kb-worker` and `kb-link`):

```bash
cd backend && .venv/bin/python ../benchmarks/retrieval/evaluate.py --out ../docs/internal/evidence/F3/benchmark.json
```

Results are recorded in `docs/internal/evidence/F3/benchmark.json`, and summarised in
`docs/internal/F3_DESIGN.md` and the F3 report. Ranking is deterministic: each query is repeated and
the evaluator asserts that the ranking is identical across repeats.

Known limits: 5 negative questions is far too few to validate an abstention threshold. Answers that
depend on the scanned pages of the 2026 SER guideline cannot be retrieved until OCR is authorised.
