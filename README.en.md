# BioPaper Agent

A source-grounded literature analysis workbench with scoped hybrid retrieval, optional evidence-first ranking, correctable research memory, and resumable tasks. Public release 56.0.0 / workflow 56.

[中文](README.md) · [Quickstart](docs/quickstart.md) · [Architecture](docs/architecture.md) · [Evaluation](docs/evaluation.md)

Users supply **their own chat and embedding API credentials**. No author API keys, credits, private papers, database or conversations are distributed. Offline regression tests use synthetic fixtures, not paid model calls.

Python 3.13; Windows tested locally. Create a virtual environment, install `python -m pip install -e ".[test]"`, copy `.env.example` to `.env`, configure both model services, then run `python -m biopaper.cli doctor`, `python -m biopaper.cli import-example`, and `python -m streamlit run app.py --server.address 127.0.0.1`.

Run tests with `python -m unittest discover -s tests -q`. SQLite/NumPy are the default; PostgreSQL/pgvector are optional. Local single-user access only; authentication, OCR and visual chart interpretation are not implemented.

The README reports historical retrieval improvements on 21 previously seen development questions. These are not independent answer-quality scores; synthetic demo documents do not reproduce that dataset.

Licensed under AGPL-3.0-or-later. See [LICENSE](LICENSE) and [third-party notices](THIRD_PARTY_NOTICES.md).
