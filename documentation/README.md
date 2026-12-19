# Freefall documentation

Freefall is a local voice agent that acts on the Mac while you speak. This page indexes the
English-language documentation by purpose.

## Start here

- [Project README](../README.md): entry page for the repository.
- [Use cases](USE_CASES.md): spoken command catalogue, what the rules understand today, and known
  gaps.
- [Decisions](DECISIONS.md): log of non-trivial product and technical decisions, with reasons and
  rejected alternatives.

## Product behavior

- [Accounts, budgets and usage](INTELLIGENCE.md): guide to planner accounts, routing options,
  usage metrics and monthly API budgets.
- [Latency and model selection](LATENCY.md): planner accounts, OpenRouter latency routing, timing
  metrics and comparison method.
- [Privacy](PRIVACY.md): what stays on the Mac, what can leave with cloud planning, logs, training
  export and user rights.
- [Lessons](LESSONS.md): local, opt-in lessons that turn failed commands into repeatable benchmark
  regression tasks.
- [Memory](MEMORY.md): memory tiers that control which local model features run, and how the
  thresholds are chosen.

## Development

- [Code style and engineering rules](CODE.md): binding style, structure, security, testing and git
  rules for code, tests and configuration.
- [Protocol](PROTOCOL.md): contract between the core and its clients, including transport, message
  types, marks and change rules.
- [Adding a language](ADDING_A_LANGUAGE.md): how to add a language pack, phrases, evaluation data
  and training data without code changes.
- [Porting to Windows and Linux](PORTING.md): host protocols, macOS-specific code and the order of
  work to port the engine.
- [Releasing](RELEASING.md): release workflow for the runtime, core and model archives, signing
  secrets, verification and install checks.
- [Offline disk image](OFFLINE_IMAGE.md): optional local first-run installer built from a payload
  of trusted artifacts, with plan and build targets.
- [Third-party assets](THIRD_PARTY.md): third-party code, models, libraries, services and typeface,
  with licenses and sources.
- [Agent rules](../AGENTS.md): repository rules for agents working in this codebase.

## Testing and evaluation

- [Benchmarks](BENCHMARKS.md): task benchmark runner, generated task sets, local fixtures,
  reproducible comparison and holdout rules.
- [Testing background work](BACKGROUND_TESTING.md): witness setup and task runs that check
  background work does not take focus or the pointer.
- [Offline challenges](CHALLENGES.md): offline challenge suites for runtime behavior and candidate
  plans, with simulated screens and controls.
- [Comparing candidate models](COMPARISON.md): offline tool for comparing candidate models over
  shared benchmark result files.
- [Validation checklist](VALIDATION.md): checklist for repeated live validation runs on a real Mac
  before publishing numbers.
- [Bugs](BUGS.md): reported bugs, automated regression coverage, and open and fixed entries.

## Research, review and planning

- [Research](RESEARCH.md): day-one research notes and measurements on speech, action selection,
  screen reading and cost.
- [Performance research](PERFORMANCE_RESEARCH.md): measured and external findings on speed,
  autonomy, memory and disk use.
- [Audit](AUDIT.md): static review of bugs, safety holes, latency, engine design and product gaps.
- [Later](LATER.md): ideas deferred until the Mac version ships, plus ordered follow-up work.
- [Costs](COSTS.md): record of API and GPU spending against the project budget.

## Component guides

- [macOS client](../clients/macos/README.md): menu bar client, protocol handling, first launch,
  setup downloads, build and tests.
- [Sight benchmark pages](../benchmark/sight/README.md): canvas-only HTML pages and answer format
  used by the sight task set.
- [First-run clips](../media/onboarding/README.md): build and render notes for the four first-run
  onboarding clips.
- [Remote GPU training](../training/remote/README.md): what is uploaded for rented-GPU training and
  how the adapter returns to the Mac.
