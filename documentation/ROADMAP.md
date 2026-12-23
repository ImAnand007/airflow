# Roadmap

The [language guide](../README.md#languages-and-control)
describes what the current packs support. This document maps the planned milestones and the
order of work. Items below are future work unless explicitly marked as baseline, and target dates
are planning dates rather than release commitments. See the [baseline](NEXT.md),
[design decisions](DECISIONS.md) and [repository map](ARCHITECTURE.md) for context.

## How work is planned and verified

1. Take work from the active milestone, starting with priority `p0`.
2. Keep each change small and focused on one concern; record relevant design decisions in
   [DECISIONS.md](DECISIONS.md).
3. Use fakes only in tests. Automated tests never touch the real Mac, network, microphone or
   installed apps. Run the suite with `.venv/bin/python -m pytest -q`.
4. Mark a milestone item complete only when its acceptance criteria hold and any measured number is
   recorded with its conditions.
5. Keep the safety gate in `runtime/safety.py` authoritative: sending, deleting, paying, password
   fields and terminal actions are classified by runtime rules, never by a model, and run without
   asking unless `--confirm` says otherwise. Keep local defaults fail closed, avoid telemetry, and
   keep audio on the Mac except in a live conversation the person turned on.

## Measured baseline

The [launch measurements](BENCHMARKS.md#fifteen-live-tasks) of 22 and 23 December 2026 are the
latest: 15 live tasks in four passes, and everyday commands with no model. Use the
[18 December measurements](NEXT.md#baseline-measurements) for historical comparisons. They predate
the expanded command vocabulary and changes to long tasks. Follow [VALIDATION.md](VALIDATION.md) and
[BENCHMARKS.md](BENCHMARKS.md) before publishing new numbers or changing time and cost ceilings.

## Milestones

### M0: Reliable core (target 2026-12-31)

Goal: Airflow never acts after a stop, approvals match the exact action, local privacy defaults
fail closed, and speed numbers are honest. No new platform starts before this foundation holds.
Reliability additions already in the tree have automated tests but still need live verification.

| Area | Planned outcome | Priority |
|---|---|---|
| core | Correct lifecycle behavior for stop, command queue and native app settle | p0 |
| safety | Bind approval to the exact action and close gaps in the confirmation gate | p0 |
| privacy | Fail-closed local defaults and logs without payloads | p0 |
| core | Keep commands in the intended window and tab, and verify transitions before acting | p1 |
| speed | Honest benchmark with timestamps from capture to effect and correct denominators | p1 |
| speed | Run the complete live suite on a Mac and publish real numbers | p0 |
| docs | Organize the repository around contracts, base documentation and templates | p1 |
| core | Complete human control: typed gestures, clipboard, menus and forms | p1 |

### M1: Speed and models (target 2027-01-31)

Goal: a warm local decision near 100 ms, a fast local screen vision model under a permissive
license, and a measured, published Spanish advantage.

| Area | Planned outcome | Priority |
|---|---|---|
| selector | One-pass selector (about 100 ms) with calibrated confidence | p1 |
| action/speed | Warm cache and faster prefilter | p1 |
| core/speed | Accessibility tree diffs between steps and nodes outside the viewport | p1 |
| vision | Local screen vision model (Qwen3.5-2B/4B and UI-Venus) on llama.cpp/MLX | p1 |
| stt | Rioplatense Spanish corpus, Moonshine tiny-es STT and sherpa-onnx | p1 |
| docs | Public ES-GUI benchmark and Spanish evaluation data | p2 |
| vision | Robust screen vision: per-window capture and grounding on macOS, Windows and Linux | p1 |

### M2: Routes and tasks (target 2027-02-15)

Goal: the user can dictate or demonstrate a repetitive task in an app without an API, save it as
a verified local Route, replay it by voice, and let it self-repair when the app changes.

| Area | Planned outcome | Priority |
|---|---|---|
| routes | Route engine with a versioned, signed format and local store | p1 |
| routes | Route recorder, compiler and runner with effect verification | p1 |
| routes/vision | Route self-repair with vision heal, diff and recertification | p1 |

### M3: Multiplatform (target 2027-03-15)

Goal: Windows, Linux X11 and Wayland behind contracts with fakes, plus signed installers.

| Area | Planned outcome | Priority |
|---|---|---|
| platform | Cross-platform contracts (PlatformBackend, PlannerBackend, Machine) and CI matrix | p1 |
| platform | Windows backend: UI Automation, capture, input, DPI and secure fields | p1 |
| platform | Linux X11/XWayland backend: AT-SPI2, capture, input and isolated Xvfb mode | p1 |
| platform | Wayland with consent: ScreenCast and RemoteDesktop portals plus libei | p2 |
| platform | Packaging and signed installers per OS with permission onboarding | p1 |

### M4: Trust and maturity (target 2027-03-31)

Goal: visible trust controls, guided learning, optional worker scaling, and durable licensing and
governance obligations.

| Area | Planned outcome | Priority |
|---|---|---|
| trust/privacy | Trust UX: risk indicator, undo, encrypted local audit log and protected sensitive fields | p1 |
| trust | Shadow learning and opt-in local memory | p2 |
| platform | Optional worker hive/swarm protocol and Linux prototype | p2 |

## Implemented, awaiting live verification

These capabilities are in the tree with automated tests using fakes. They still need a live run on
the Mac before any number or claim about them is published.

| Area | What is in the tree | What a live run must confirm |
|---|---|---|
| Live conversation | A spoken conversation with a live model (`runtime/realtime/`), Gemini Live and OpenAI Realtime backends, barge-in and tools. | Both backends against the live service. See [CONVERSATION.md](CONVERSATION.md). |
| Spoken output | The host `Voice` capability and the reply-reading policy (`runtime/host/speech.py`, `runtime/speak.py`); the live conversation plays the model's audio and the command loop speaks its answers (`runtime/announcing.py`). | The synthesizer on a real Mac. |
| Guide mode | The policy, request detection, step numbering and prompt (`runtime/guide/`, `data/prompts/guide.txt`); the saved mode is enforced before every action (`runtime/guide/gate.py`). | A guide session on a real Mac. |
| Model vendors | Every vendor in `data/providers.yaml`, discovery, the native Anthropic Messages wire and request quirks. | A live call per vendor; only OpenRouter, the `claude` CLI and the `codex` CLI have recorded measurements. |
| Looking | A picture on every turn with `look.strict` off (`runtime/look.py`, `runtime/frames/`). | Capture, encoding and sending on a real Mac, and the effect of `look.strict: true`. |
| Judge | Typed questions with a time limit and a local fallback (`runtime/judge/`, `runtime/judging/`). | The thresholds and the model's answers against the live services. See [JUDGE.md](JUDGE.md). |
| Background | Working in a window that is not in front, now on by default (`background.enabled: true`). | The background task battery with the witness, in both app orders. |
| App notes | Standing per-app preferences the planner follows (`runtime/appnotes/`). | The planner following them in a real app. |
| Things that move | Steering, placing and aiming on the Mac (`runtime/steering/`, `runtime/placing/`, `runtime/aiming/`). They ran live on [four games](BENCHMARKS.md#fifteen-live-tasks). | Repeated runs, and other windows than those games. The larger numbers are simulated. |
| Prepared actions | Lines that wait for words, for a control or for a place (`runtime/wordwait/`, `runtime/moving/`). | The time from the words to the action on the real screen. |
| MCP server | Driving Airflow from another agent (`runtime/mcp/`, [MCP.md](MCP.md)). | A client session on the real Mac. |

## Recommended order now

1. Publish the signed app and the model packs, so that a person can install Airflow without a
   checkout.
2. Re-verify the reliability baseline in the installed app and define targets before optimizing.
3. Run the complete live Mac suite and publish real numbers with their conditions and caveats.
4. Run the new capabilities above on the Mac: the live conversation, the spoken output, guide mode,
   the new vendors, looking with `look.strict` off, the judge and background work.
5. Connect accessibility tree diffs, evaluate local screen vision and complete human control.
6. Freeze cross-platform contracts and implement the Windows and Linux backends.
