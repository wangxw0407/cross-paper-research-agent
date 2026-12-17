# Benchmarks

Use `per_case` to inspect individual queries and `mean` to compare averages. The [evaluation guide](../docs/evaluation.md) describes the reference pages and evidence budget.

Historical summaries are separated by retrieval, task routing and state storage. Each retains its own baseline and scope; these are not one unified answer-accuracy score. See [evaluation](../docs/evaluation.md).

`retrieval/evaluate.py` recomputes top-k page-recall, reciprocal rank, hit rate and reference-quote coverage from user-supplied ranked evidence and references. It does not call a model. The synthetic metric example checks formulas, not historical quality. Original research PDFs and private model caches are not distributed.

After installing the project, use the same Python environment from the repository root:

```bash
python benchmarks/retrieval/evaluate.py benchmarks/retrieval/synthetic-metric-example.json --k 5
```

Historical summaries · [Retrieval](retrieval/historical-summary.json) · [Routing](intent_routing/historical-summary.json) · [Storage](storage/historical-summary.json)
