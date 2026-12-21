# Choosing tests

Run only the tests that exercise the change. Include the caller and any shared contract that
changed. Keep unrelated suites out of the local run. Use fakes for the screen, apps, hardware,
models and network. No live commands or downloads are needed. A fake that stands in for the Mac
must answer in the types the Mac answers in, not convenient Python ones: a long text read whole
past the host's cut, a node's children as the host's own array, a page address as a URL object.
`tests/actions/test_background_host_types.py` is the model to follow.

## Find and run one behavior

From the repository root, list cases without running their test bodies.

```sh
.venv/bin/python -m pytest --collect-only -q tests/vision
.venv/bin/python -m pytest --collect-only -q
```

Choose a file, a name within that file or the smallest set of related files.

```sh
.venv/bin/python -m pytest -q tests/routing/test_general.py
.venv/bin/python -m pytest -q tests/vision/test_surfaces.py -k hidden
.venv/bin/python -m pytest -q tests/safety/test_direct.py tests/safety/test_confirm_stop.py
swift test --package-path clients/macos --filter everyClipKnowsItsStep
```

Use `make test` only for integration or an explicit full run. The [Python workflow](../.github/workflows/python.yml)
runs the suite on Ubuntu for pull requests. Pushes to main also cover macOS and a portable
subset on Windows. The [Swift workflow](../.github/workflows/swift.yml) covers the macOS client.
The benchmarks in the table use simulated inputs. Running live benchmarks is a separate operation.

## Python inventory

Counts from pytest collection on 2026-12-20. Each parameter combination has its own case.
The initial 13,901 cases in 685 files became 13,780 in 688 files. Comparing full pytest node IDs
gives 174 removed and 53 added, including renames. The net decrease is 121. Removed cases
mainly enforced particular profile wording, fixed word lists, board coordinates and risk
exceptions tied to app identities. Coverage now includes visible fields, arbitrary surfaces,
destination changes and direct execution. Dialog tests cover the optional review mode.

| Folder under [tests](../tests) | Cases | Files | What a failure points to |
|---|---:|---:|---|
| [accessibility](../tests/accessibility) | 406 | 30 | Reading controls, focus, windows and menus |
| [actions](../tests/actions) | 1,219 | 40 | Keyboard, text, clipboard, pointer and drag operations |
| [benchmarks](../tests/benchmarks) | 1,651 | 54 | Simulated tasks, expected results and scoring |
| [commands](../tests/commands) | 776 | 49 | Partial speech, command ordering, cancellation and replay |
| [host](../tests/host) | 26 | 1 | Platform interfaces and their fakes |
| [inference](../tests/inference) | 199 | 20 | Local model inputs, selection and inference adapters |
| [packaging](../tests/packaging) | 743 | 43 | Build manifests, distribution and installation |
| [planning](../tests/planning) | 1,641 | 84 | Sessions, evidence, progress and completion |
| [privacy](../tests/privacy) | 861 | 51 | Redaction, cloud boundaries, sensitive fields and captures |
| [protocol](../tests/protocol) | 350 | 11 | Messages between the core and the client |
| [providers](../tests/providers) | 371 | 24 | Planner adapters, responses and errors |
| [routing](../tests/routing) | 2,616 | 66 | Spoken commands, languages, search and app resolution |
| [safety](../tests/safety) | 750 | 45 | Risk classification, execution policy, stop and stale targets |
| [support](../tests/support) | 32 | 5 | Shared test fixtures and helpers |
| [system](../tests/system) | 513 | 38 | Startup, configuration, service and local server |
| [training](../tests/training) | 65 | 6 | Dataset preparation and training utilities |
| [transcription](../tests/transcription) | 557 | 42 | Speech recognition, vocabulary, names and corrections |
| [vision](../tests/vision) | 614 | 38 | Screen text, image boundaries, visible targets and coordinates |
| [voice](../tests/voice) | 390 | 41 | Audio processing, activation and listening |

## Task benchmark

`data/eval/agent_tasks.yaml` holds the task benchmark: 55 multi-step requests, each with a Spanish
and an English wording, a `max_seconds` and one or more `tags` (`web`, `search`, `answer`, `files`,
`cross-app`, `turns`, `draw`, `follow` and so on). `python -m benchmark.tasks --file
data/eval/agent_tasks.yaml --list` prints them and runs none; `--tags` runs a subset. The runner is
`benchmark/tasks.py`, and every check reads the state the Mac ends in: the address, the title, the
front app, visible text, page text, the clipboard, files, the answer, or the lines the agent carried
out. Each run uses a scratch folder directly in the user's home folder,
`~/freefall-benchmark-sandbox` (`benchmark/sandbox.py`): created empty and seeded with `alpha.txt`,
`beta.txt` and `gamma.txt`, then removed, so Finder and TextEdit touch only that folder. Three tasks
also give `follow`, a second request said after the first ends and checked from the same state.
[BENCHMARKS.md](BENCHMARKS.md) covers the rest of the harness.

## macOS client

[clients/macos/Tests](../clients/macos/Tests) contains 400 Swift Testing declarations in 62 files.
Some have multiple arguments. Their count is separate from pytest cases.

| Target | Declarations | Coverage |
|---|---:|---|
| FreefallCoreTests | 37 | Core state and service coordination |
| FreefallProtocolTests | 18 | Wire format and decoding |
| FreefallSetupTests | 79 | Installation and setup |
| FreefallTests | 21 | App integration, permissions and menu bar |
| FreefallUITests | 245 | Onboarding, preferences, status and overlays |
