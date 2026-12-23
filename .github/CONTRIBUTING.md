# Contributing to Airflow

Thank you for helping. You don't need a Mac for much of this: routing rules, language packs, offline
benchmarks and documentation run on Linux and Windows too.

1. Run `uv sync --locked`, then `.venv/bin/python -m tools.checks.demo --lang en "open Notes"`.
2. Pick something small, or an open issue. The [full guide](../documentation/CONTRIBUTING.md) lists
   good first changes.
3. Run the tests of the part you changed with `.venv/bin/python -m pytest -q <test paths>`. They use
   fakes and never touch your computer.
4. Open a pull request that says what changed, why, and how you tested it.

The [full guide](../documentation/CONTRIBUTING.md) also has the rules, the checks and the commit
format. Everyone here follows the [code of conduct](CODE_OF_CONDUCT.md).
