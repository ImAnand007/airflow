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
- Set up the environment with `uv sync` and run the full suite with the project interpreter:
  `.venv/bin/python -m pytest -q`.
- Keep one concern per commit and check `git diff --staged` before committing. Every bug fix gets a
  test that fails before the fix.
- Update [README.md](../README.md) for user-visible behavior changes, record new measurements in
  [RESEARCH.md](RESEARCH.md), and add a short entry to [DECISIONS.md](DECISIONS.md) for product or
  architecture decisions.
- Open a pull request explaining what changed, why and how it was tested, and link the issue it
  closes. Do not add co-author or AI attribution lines.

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
