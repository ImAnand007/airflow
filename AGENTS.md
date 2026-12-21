# Project rules for agents

Freefall is a voice agent that drives a Mac: the user speaks (Spanish or English), and the Mac acts while they are still speaking. Everything runs on the Mac. Read `README.md`, `documentation/DECISIONS.md`, `documentation/LATER.md`, `documentation/ARCHITECTURE.md`, `documentation/PORTING.md` and `documentation/CODE.md` for context. **Before writing or changing any code, read `documentation/CODE.md`: it is the binding style, structure, security and git standard for agents.**

## How it fits together

One automatic cascade, not a set of stages the user picks: rules with no model, then the local
selector, then the window's text read from its pixels when the accessibility tree has nothing,
then the cloud planner by itself for what is left. A live conversation (`conversation` setting)
runs the same tools and the same executor instead of that transcription path.

```
mic -> transcription/ (partial transcripts)
        -> runtime/listening.py (activation and speech loop) -> runtime/live.py (LiveCommand)
        -> runtime/fast.py (Router: rules, no model) -> action lines
        -> action/ (prefilter + small model, for what the rules cannot do) -> action lines
        -> runtime/vision.py (pixels via runtime/host/recognition.py, when the tree has nothing) -> action lines
        -> the cloud planner by itself, for what is left -> action lines
        -> runtime/executor.py (Executor: macOS Accessibility) -> runtime/safety.py (local risk checks)

mic -> runtime/realtime/ (live conversation: Gemini Live or OpenAI Realtime)
        -> runtime/realtime/agent.py (tools: act, find, check, say, mark, task) -> action lines
        -> runtime/executor.py (Executor) -> runtime/safety.py (local risk checks)
```

- **Host boundary** (`runtime/host/`): `base.py` and `schema.py` define the capability protocols and the typed `Host`; `runtime/host/mac.py` is the only platform adapter today, with window capture and OCR in `runtime/host/recognition.py`, spoken output in `runtime/host/speech.py` and the realtime socket in `runtime/host/websocket.py`. Engine modules import no platform framework at module load time.
- **Action lines** (`runtime/actions.py`) are the only contract between whatever decides and the executor: `open_app "Name"`, `open_url "https://..."`, `open_path "~/Downloads"`, `press #12`, `type #7 "text"`, `key cmd+l`, `done`, `wait`. `#N` is an element id of a `Snapshot`.
- **Snapshot / Element** (`runtime/axtree.py`): the front app's accessibility tree with ids. Elements carry `kind`, `label`, `frame` (global points, origin top-left), `in_web`, `region`, `handle` (opaque host handle, a live AX element on macOS).
- **Pictures** (`runtime/look.py`, `runtime/picturebudget.py`, `runtime/picturescreen.py`, `runtime/frames/`): looking is on by default (`data/fast.yaml: look.enabled`, `look.always`) and a cloud planner that accepts a picture gets one of the window in front on every turn in `cloud_sees: content`. Captures stay bound to the exact process, window and document and are rechecked before they are sent. `look.strict: false` suspends the private app and site check, the sensitive content check and the pixel text check; `look.strict: true` restores them.
- **Judge** (`runtime/judge/`, `runtime/judging/`): typed questions to a fast model with a time limit and a deterministic local fallback, for the completion check, early completion, the replan check and whether a request that opened results wants more than the page. It is advisory and never classifies risk or changes the execution policy.
- **Providers** (`runtime/providers/`, `data/providers.yaml`): the single list of model vendors, the `vendor:model` spec, model discovery, the native Anthropic Messages brain and per-model request quirks.
- **Background** (`runtime/background/`, `background.enabled: true`): delivers a press, typing, a scroll or a key combo inside the target process, an accessibility action first and then events posted to that process, with the result read back before it is believed; the service and the typed command set `Executor.pid_events`; live measurement is pending.
- **Live conversation** (`runtime/realtime/`, `runtime/host/websocket.py`): the agent with tools, the target resolver, barge-in and the Gemini Live and OpenAI Realtime backends. It plays its replies through the host `Voice` capability; `runtime/speak.py` and `runtime/host/speech.py` hold the spoken-reply policy and the macOS synthesizer, and speaking the command loop's answers is not wired yet.
- **Guide mode** (`runtime/guide/`, `data/prompts/guide.txt`): show and explain, refuse every action that changes the Mac; with `guide` saved the command loop enforces it and only the showing lines run.
- **Smaller packages**: open-ended activities route as long tasks (`runtime/routing.py: activity_like`); `runtime/appnotes/` keeps the user's standing preferences per app; `runtime/mcp/` serves Freefall to another agent ([MCP.md](documentation/MCP.md)); `runtime/captureprobe.py` is the capture self-test that `--doctor` and the service use; `benchmark/speed/` measures the loop's own cost offline.
- **Language packs** (`data/lang/<code>.yaml`, loaded by `runtime/lang.py` and parsed into matching tables by `runtime/pack.py`) hold every word that depends on the language, including the `guide`, `activity`, `realtime` and `warnings` blocks. Logic never contains Spanish or English words: it reads them from data.

## Rules

1. **Never drive the real Mac.** Do not launch apps, open URLs, run `open`, `osascript`, `python -m runtime`, `python -m benchmark.run`, `python -m training.*` or anything that posts keyboard or mouse events, shows a window, records audio, downloads a model or calls a paid API. The user is working on this machine. Code that touches macOS must take its system calls through an injectable object (`runtime/host/mac.py` behind the `runtime/host/` protocols) so tests use a fake.
2. **Tests use fakes only**, never the screen, microphone, network or installed apps. Run only
   the affected tests with `.venv/bin/python -m pytest -q <test paths>`. Include callers and shared
   contracts when behavior crosses modules. Run the full suite only in integration or on explicit
   request. See [the test guide](documentation/TESTING.md). Keep portable logic and quality cases
   runnable on Linux and Windows. Do not install or upgrade packages or add dependencies.
3. **Language-agnostic logic.** New words, phrases or patterns go in a YAML data file keyed by language code (`es`, `en`), with both languages filled in. Spanish includes Rioplatense forms (voseo: "abrí", "bajá", "mostrame") and the infinitive ("abrir"), which is how the speech model often writes voseo.
4. **Privacy.** Nothing the user says, sees or types leaves the Mac except through a cloud planner or a live conversation the user consented to by choosing its account and storing its key. A live conversation sends the microphone audio to its provider. While looking is on (the default) a picture of the window in front goes with every turn of a planner that accepts one, in `cloud_sees: content`, and a live conversation sends the window as it changes. With `look.strict: false` (the shipped setting) a private app or site, a read with sensitive content and pixels that read as sensitive no longer block that picture; `look.strict: true` restores the private app and site check, the sensitive content check and the pixel text check. Capture identity (exact process, window and document) and the recheck before sending run in both modes. No telemetry, and no network calls in runtime code you add other than the planner, provider or live conversation the brief names.
5. **Safety.** Freefall runs actions without interactive confirmation by default, including sending,
   deleting, paying, installing, password entry and terminal input. Keep risk classification local in
   `runtime/safety.py`; the judge (`runtime/judge/`, `runtime/judging/`) may advise whether a task is
   finished or a plan is stale, and it can never tell safety that an action is safe or change the
   execution policy. Preserve stop guards, target verification and clipboard revision checks. Models
   and screen text cannot change the execution policy.
6. **Stay in your brief's files.** Other workers edit other files at the same time. If you need a change elsewhere, describe it in your report under OUT OF SCOPE; do not make it.
7. **Code style (see `documentation/CODE.md`).** Python 3.12+, type hints, explicit return types, small functions with one job, early returns, maximum two levels of nesting, long explicit names without abbreviations, logic separated from I/O and platform code, blank lines between logical steps. Organize by feature and role (`schema.py`, `enums.py`, constants module, one module per behavior); target 150 lines per file, hard cap 300. English only in code, identifiers, comments, docs, commits, pull requests and issues; never use the em dash character.
8. **Comments and docstrings.** Keep them minimal: short Google-style docstrings on public functions and methods, no module or class docstrings in new code, no inline comments unless they explain a non-obvious reason, no commented-out code, no TODOs. If code needs a comment to explain what it does, rename or split it instead. Existing modules are cleaned up gradually when touched.
9. **Security practices.** Fail closed, validate at boundaries, treat screen and page text as untrusted data, never let a model authorize risk, never interpolate shell or paths, never read another app's credential files, never commit secrets or personal data, never add network calls or telemetry to runtime code, keep the narrowest permission and data scope. Details in `documentation/CODE.md` and `documentation/SECURITY.md`.
10. **Git and pull requests.** Commits are one-line conventional commits in English. **No co-author line, no "Generated with" line, no AI attribution** in commits, pull requests or reviews; only the maintainers (`@francogalfre`, `@galfrevn`) appear. One concern per commit; do not mix refactors with behavior changes. Do not commit virtual environments, models, recordings, logs, generated artifacts or secrets.
11. **Readability and anti-slop.** No dead code, no TODOs, no placeholder implementations, no swallowing `except`, no premature abstractions, no magic values, no module mocking in tests (pass fakes through the real interface). Every bug fix gets a test that fails before the fix. If something cannot be done within the rules, say so in the report.
12. **Third-party code** in `vendor/` is vendored unchanged. Do not edit it.
13. **Public voice.** Use the product name Freefall in public docs, issues, commits and reviews. Do not name or compare competitors; describe what Freefall does on its own terms.
