# Contributing

Use Python 3.13 and an isolated environment. Install `python -m pip install -e ".[test]"`, then run `python -m unittest discover -s tests -q`. Core tests must not require live API credentials, private PDFs or author databases. Use temporary fixtures and mocks.

Open an issue describing the problem and reproduction before a large change. For fixes, explain behavior, validation and remaining limits. Do not attach credentials, user conversations or copyrighted full texts. Contributions are provided under the project's AGPL-3.0-or-later license.

Before opening a pull request, run `python scripts/check_public_tree.py` from the repository root. For UI changes, reproduce the behavior using the [synthetic papers](examples/questions.md).
