# Contributing

Freefall is a local voice desktop agent that executes actions on your computer while you speak. It
currently targets macOS. Before opening a pull request, read [AGENTS.md](../AGENTS.md),
[ROADMAP.md](ROADMAP.md), [ARCHITECTURE.md](ARCHITECTURE.md) and [CODE.md](CODE.md).

## Non-negotiable rules

1. **Tests with fakes.** Tests never touch the real computer, microphone, network, installed apps or
   paid APIs. Platform backends are injected as fakes.
2. **No new dependencies** without justification in the issue and approval from the owner.
3. **Language-agnostic logic.** Words and patterns live in `data/lang/<code>.yaml` with both `es`
   and `en` complete; Spanish includes Rioplatense voseo and infinitives.
4. **Privacy by default.** Nothing the user says, sees or types leaves the machine without explicit
   consent, and there is no telemetry.
5. **Safety outside the model.** Sending, deleting, paying, typing into password fields and terminal
   actions are confirmed by `runtime/safety.py`, never by a model. Do not weaken the confirmation
   gate.
6. **Clean licenses.** Use only permissively licensed models and data (MIT, Apache 2.0, CC BY),
   record additions and attribution in [THIRD_PARTY.md](THIRD_PARTY.md), and keep non-commercial or
   research-only models out of the core.
7. **Done, not placeholders.** No dead code, TODOs or fake implementations. If something cannot be
   done under these rules, say so in the pull request.
8. **Style and structure.** New code follows [CODE.md](CODE.md): small files, single-purpose
   functions, explicit names, blank lines between steps, minimal comments and logic separated by
   feature and role. Code, commits, pull requests and issues are in English, and never use the em
   dash character.
9. **No AI attribution.** Use one-line conventional commits (`type(scope): summary`) with no body,
   footer or trailers, and no co-author or "Generated with" lines. Only the maintainers
   (`@francogalfre`, `@galfrevn`) appear as authors. Pull request titles follow the same
   conventional format and are checked by the `title` workflow.

## Workflow

- Pick an open issue from the active milestone in [ROADMAP.md](ROADMAP.md), starting with `p0`.
- Create a branch named `feat/<issue>-<slug>` or `fix/<issue>-<slug>`.
- Set up the environment with `make setup` (`uv sync --locked`), then run the Python suite with
  `make test` (`.venv/bin/python -m pytest -q`). A focused run takes test paths, for example
  `.venv/bin/python -m pytest -q tests/safety/test_safety.py`.
- Keep one concern per commit and check `git diff --staged` before committing. Every bug fix gets a
  test that fails before the fix.
- Update [README.md](../README.md) for user-visible behavior changes, record new measurements in
  [RESEARCH.md](RESEARCH.md), and add a short entry to [DECISIONS.md](DECISIONS.md) for product or
  architecture decisions.
- Open a pull request explaining what changed, why and how it was tested, and link the issue it
  closes. Do not add co-author or AI attribution lines.

## Test layout

Choose a domain by the behavior under test. Put new cases in
`tests/<domain>/test_<behavior>.py` and include `__init__.py` in each package.
For example, `tests/privacy/test_draft_egress.py` covers the privacy of draft commands.
`tests/safety/test_paste_dispatch.py` checks what happens if the clipboard changes before a paste.

Keep shared deterministic fakes and fixtures in `tests/support/`. Use package imports such as
`from tests.support.focus_fakes import FakeReader`. Pass fakes through the production interface
for platform operations. The keyboard, layout and clipboard guards in `tests/conftest.py`
illustrate this pattern.

## Checks

The [Makefile](../Makefile) is the local entry point; [SETUP.md](SETUP.md) lists the prerequisites.
`make ci` runs `lint`, `test`, `swift-test` and `site-check`.

- `make lint` runs `actionlint`, `shellcheck` on `clients/macos/scripts/build-app.sh`, Python
  bytecode compilation and source size checks. It does not run Ruff: the GitHub `quality` workflow
  runs pinned Ruff 0.17.8 (`ruff check`, configured in `pyproject.toml`) plus link checks,
  whitespace checks and `bash -n` over every tracked shell script.
- `make test` runs the full pytest suite on macOS and Linux. On pushes to `main`, the Windows CI job
  runs only the portable logic subset listed under `windows-logic` in
  `.github/workflows/python.yml`. Keep `runtime/pack.py`, `runtime/listening.py` and the quality
  summary cases in `tests/benchmarks/test_quality.py` free of platform imports.
- `make swift-test` runs `swift test --package-path clients/macos`. CI also runs it with
  `--parallel` and with `-Xswiftc -DFREEFALL_DEVELOPMENT`, then builds the production executable
  with `swift build -c release --product Freefall`. In that `production-release` CI mode only, CI
  also runs `python3 -m tools.checks.smoke_offline_setup` from the repository root. On an Apple
  Silicon Mac with macOS 14 or later you can run the same smoke command locally; it needs no disk
  image. See `.github/workflows/swift.yml` and
  [OFFLINE_IMAGE.md](OFFLINE_IMAGE.md#offline-setup-smoke-check).
- App and packaging targets: `make app-plan` and `make dev-app` for the local Swift app;
  `make dmg-plan` and `make dmg` for disk images; `make offline-dmg-plan` and `make offline-dmg`
  with exported `PAYLOAD`, and `make verify-offline-dmg` with exported `IMAGE`, for local offline
  images. See [LOCAL_APP.md](LOCAL_APP.md), [RELEASING.md](RELEASING.md) and
  [OFFLINE_IMAGE.md](OFFLINE_IMAGE.md).

### Stress

`make stress` runs a subset of the Python tests in five reproducible file orders starting from
seed `210000`. Each round increments the seed, runs a fresh process with varying switch intervals
and stops on the first failed round. The following command replays the second round.

```sh
.venv/bin/python -m tools.checks.stress --rounds 1 --seed 210001
```

The manual `stress` GitHub workflow runs on Ubuntu with `rounds` (`1`, `5`, `10`, `25`, `50`) and
`seed` inputs. It is advisory and separate from the default CI. It helps expose order-dependent
state leaks between keyboard, cancellation, privacy and other tests that use fakes.

## Repository structure

See [ARCHITECTURE.md](ARCHITECTURE.md) for the current folder map, the runtime flow and the planned
contracts for future platforms and Routes. Do not move code without frozen contracts and tests.
Support for other platforms and Routes is future work tracked in [ROADMAP.md](ROADMAP.md).

## Licenses

Freefall is distributed under the Apache License 2.0 in [LICENSE](../LICENSE), with the preserved
MIT notice in [LICENSE-MIT](../LICENSE-MIT). Third-party components and models keep their own
licenses and attribution, listed in [THIRD_PARTY.md](THIRD_PARTY.md).

## Security reports

See [SECURITY.md](SECURITY.md). Do not open public issues with exploit details.
