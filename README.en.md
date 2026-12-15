# Cross-Paper Research Agent

[![Checks](https://github.com/wangxw0407/cross-paper-research-agent/actions/workflows/tests.yml/badge.svg)](https://github.com/wangxw0407/cross-paper-research-agent/actions/workflows/tests.yml)

A literature analysis workbench with scoped hybrid retrieval, traceable citations, correctable research memory, and resumable tasks. Ask questions, compare papers, produce reading reports, and explore research gaps within an explicit document scope.

[中文](README.md) · [Quickstart](docs/quickstart.md) · [Architecture](docs/architecture.md) · [Configuration](docs/configuration.md) · [Evaluation](docs/evaluation.md)

## Demo · 50 seconds

**Does a 3 cm difference mean white light is better?** Compare two synthetic studies, open the cited PDF pages, record a missing detail and follow up in the same conversation.

![Compare studies, check citations and follow up](assets/demo.gif)

[Download the 1080p video · Chinese captions](https://github.com/wangxw0407/cross-paper-research-agent/raw/refs/heads/main/assets/cross-paper-demo.mp4) · [Try the example](examples/questions.md) · [Browse the source](src/README.md)

## Features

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

Historical results on 21 previously seen development questions, with the same scope, queries and final evidence budget:

| Metric | Original hybrid retrieval | Evidence-first retrieval |
| --- | ---: | ---: |
| Recall@5 | 0.5516 | 0.7770 |
| MRR@5 | 0.4897 | 0.7794 |
| Hit@5 | 0.7619 | 0.9524 |

See [Evaluation](docs/evaluation.md) for methodology and additional results.

## Development

Run `.venv/Scripts/python.exe -m unittest discover -s tests -q` on Windows, or `.venv/bin/python -m unittest discover -s tests -q` on Linux.

Implementation is in `src/biopaper/`; documentation, examples, benchmark summaries and offline tests are organized separately.

Licensed under AGPL-3.0-or-later. See [LICENSE](LICENSE), [third-party notices](THIRD_PARTY_NOTICES.md), and [contributing](CONTRIBUTING.md).
