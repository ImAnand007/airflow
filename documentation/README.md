# Airflow documentation

Airflow can start acting on your Mac while you speak. See [languages and control](../README.md#languages-and-control)
for experimental coverage and limitations. To try the command
router without downloading models or granting microphone access, start with the
[offline demo](../README.md#setup).

## Run Airflow

| Task | Guide |
| --- | --- |
| Prepare a Mac, install dependencies and check permissions | [Setup](SETUP.md) |
| Run the menu bar app against a checkout | [Local app](LOCAL_APP.md) and [macOS client](../clients/macos/README.md) |
| Find examples of spoken commands | [Use cases](USE_CASES.md) |
| Choose an account and a model, and see what they cost | [Accounts and usage](INTELLIGENCE.md) |
| Let another agent drive Airflow | [MCP](MCP.md) |
| Understand data flows and permissions | [Privacy](PRIVACY.md) and [security](SECURITY.md) |
| Choose local models and understand memory limits | [Memory policy](MEMORY.md) and [lessons](LESSONS.md) |
| Hold a live spoken conversation | [Conversation](CONVERSATION.md) |
| Read local Airflow debug logs | [Debug log reader](DEBUG.md) |
| Check screen results with a fast model | [Judge](JUDGE.md) |
| Use Gemini Live text planning | [Live planning](LIVE_PLANNING.md) |

## Change the code

Start with [contributing](CONTRIBUTING.md), the [engineering standard](CODE.md) and the
[code of conduct](../.github/CODE_OF_CONDUCT.md). Automated contributors should also read the
[repository instructions](../AGENTS.md).

- Follow a command from recognition to execution in the [architecture](ARCHITECTURE.md).
- Check how the core talks to a client in the [protocol](PROTOCOL.md).
- Read the [design decisions](DECISIONS.md) before changing behavior.
- [Add a language](ADDING_A_LANGUAGE.md) or review [platform boundaries](PORTING.md).
- Check the [roadmap](ROADMAP.md), [known issues](BUGS.md) and [deferred work](LATER.md).

## Verify a change

The [benchmark guide](BENCHMARKS.md) starts with the results measured for the launch, every pass of
them, and then helps to choose a workload. The [offline challenges](CHALLENGES.md) exercise commands
on simulated screens. The [benchmark pages](BENCHMARK_PAGES.md) are games and software that time any
desktop agent the same way. [Vision checks](VISION.md) measure local image processing. See
[background testing](BACKGROUND_TESTING.md) for commands that must preserve foreground focus. The
[speed benchmark](../benchmark/speed/README.md) times the loop's own cost offline, and
`.venv/bin/python tools/checks/frames.py` prints the picture pipeline timings.

For comparisons, use the [evaluation method](COMPARISON.md) and
[validation checklist](VALIDATION.md). Keep synthetic and live results separate.
The [latency guide](LATENCY.md) covers model and provider comparisons.

## Package and distribute

Follow the [offline disk image guide](OFFLINE_IMAGE.md) for a trusted local build.
The [release guide](RELEASING.md) covers signing, notarization and distribution.
Review the [third-party notices](THIRD_PARTY.md) and [changelog](CHANGELOG.md) before shipping.

## Component guides

See the [onboarding assets](../media/onboarding/README.md) for the first-run flow,
the [sight fixtures](../benchmark/sight/README.md) for canvas-based tasks and
[remote training](../training/remote/README.md) for the optional training environment.
The [cost log](COSTS.md) records spending on experiments up to 17 December 2026.

## Historical records

The [December 2026 baseline](NEXT.md), [audit](AUDIT.md), [research](RESEARCH.md) and
[performance experiments](PERFORMANCE_RESEARCH.md) describe specific revisions or measurements.
The [training plan](TRAINING_PLAN.md) describes proposed experiments.
