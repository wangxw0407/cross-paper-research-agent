# Cross-Paper Research Agent

[![Checks](https://github.com/wangxw0407/cross-paper-research-agent/actions/workflows/tests.yml/badge.svg)](https://github.com/wangxw0407/cross-paper-research-agent/actions/workflows/tests.yml)

**Ask questions across selected PDFs, compare methods and check each answer against the cited pages.**

- **Organize papers.** Import PDFs in batches, deduplicate them and select a topic or individual papers.
- **Compare studies.** Review methods, findings and limitations side by side and download a reading report.
- **Trace citations.** Open a cited page alongside the retrieved passage to check numbers and conditions.
- **Follow up and correct.** Save preferences and research constraints. Mark unsupported claims to exclude affected memories from later analysis.
- **Explore research gaps.** Identify missing evidence and propose questions to test.

[中文](README.md) · [Quickstart](docs/quickstart.md) · [Architecture](docs/architecture.md) · [Configuration](docs/configuration.md) · [Evaluation](docs/evaluation.md)

## Full walkthrough · 60 seconds

**What signals guide retrieval in Self-RAG, CRAG and Adaptive-RAG?** Select three papers from a library of fifteen, compare their methods, open a cited PDF page and follow up with saved reading preferences.

![Select papers, ask a question and inspect a cited PDF page](assets/demo.webp)

[Download MP4 · 1080p, Chinese captions](https://github.com/wangxw0407/cross-paper-research-agent/raw/refs/heads/main/assets/cross-paper-demo.mp4) · [Papers and steps](examples/research-demo.md) · [Source guide](src/README.md)

## Implementation

- PDF import, content-based deduplication, categories, and explicit document scope.
- BM25, semantic retrieval and RRF, with optional evidence-first listwise ranking.
- Task planning, per-paper analysis, citation checking and bounded answer repair.
- Research preferences, task cards, conclusion dependencies and correction.
- FastAPI, SSE replay, idempotent submissions and checkpoint-based recovery.
- SQLite/NumPy by default; PostgreSQL and pgvector as optional backends.

## Quickstart

Python 3.13. Windows and Linux are checked in CI.

```powershell
git clone https://github.com/wangxw0407/cross-paper-research-agent.git
cd cross-paper-research-agent
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[test]"
Copy-Item .env.example .env
```

Fill in your chat and embedding service settings in `.env`, then run:

```powershell
.\.venv\Scripts\python.exe -m biopaper.cli doctor
.\.venv\Scripts\python.exe -m biopaper.cli import-example
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1
```

Open http://127.0.0.1:8501 . For Linux commands, see [Quickstart](docs/quickstart.md).

## Retrieval results

Both runs use the same development queries, document scope and reference pages. Scores cover the top five results.

| Metric | Original hybrid retrieval | Evidence-first retrieval |
| --- | ---: | ---: |
| Recall@5 | 0.5516 | 0.7770 |
| MRR@5 | 0.4897 | 0.7794 |
| Hit@5 | 0.7619 | 0.9524 |

See [Evaluation](docs/evaluation.md) for methodology and additional results.

## Development

Run `.venv/Scripts/python.exe -m unittest discover -s tests -q` on Windows, or `.venv/bin/python -m unittest discover -s tests -q` on Linux.

Follow a question through the [source guide](src/README.md), run a focused [regression test](tests/README.md), or [recompute retrieval metrics](benchmarks/README.md) from ranked evidence.

Licensed under AGPL-3.0-or-later. See [LICENSE](LICENSE), [third-party notices](THIRD_PARTY_NOTICES.md), and [contributing](CONTRIBUTING.md).
