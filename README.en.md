# Cross-Paper Research Agent

A source-grounded literature analysis workbench with scoped hybrid retrieval, optional evidence-first ranking, correctable research memory, and resumable tasks.

[中文](README.md) · [Quickstart](docs/quickstart.md) · [Architecture](docs/architecture.md) · [Evaluation](docs/evaluation.md)

Python 3.13; Windows tested locally. Create a virtual environment, install `python -m pip install -e ".[test]"`, copy `.env.example` to `.env`, configure both model services, then run `python -m biopaper.cli doctor`, `python -m biopaper.cli import-example`, and `python -m streamlit run app.py --server.address 127.0.0.1`.

Run tests with `python -m unittest discover -s tests -q`. SQLite/NumPy are the default; PostgreSQL/pgvector are optional.

The retrieval evaluation uses 21 previously seen development questions. See [Evaluation](docs/evaluation.md) for methodology and additional results.

Licensed under AGPL-3.0-or-later. See [LICENSE](LICENSE) and [third-party notices](THIRD_PARTY_NOTICES.md).
