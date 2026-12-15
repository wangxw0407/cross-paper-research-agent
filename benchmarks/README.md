# Benchmarks

Historical summaries are separated by retrieval, task routing and state storage. Each retains its own baseline and scope; these are not one unified answer-accuracy score. See [evaluation](../docs/evaluation.md).

`retrieval/evaluate.py` recomputes top-k page-recall, reciprocal rank, hit rate and reference-quote coverage from user-supplied ranked evidence and references. It does not call a model. The synthetic metric example checks formulas, not historical quality. Original research PDFs and private model caches are not distributed.
