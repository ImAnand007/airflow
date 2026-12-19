# Roadmap

Freefall is a local-first voice agent for macOS: the user speaks Spanish or English and Freefall
acts on the Mac while they are still speaking. This document maps the planned milestones and the
order of work. Items below are future work unless explicitly marked as baseline, and target dates
are planning dates rather than release commitments. For measured status, open verification steps
and implementation handoff, see [NEXT.md](NEXT.md). Recorded design choices are in
[DECISIONS.md](DECISIONS.md), and the repository map is in [ARCHITECTURE.md](ARCHITECTURE.md).

## How work is planned and verified

1. Take work from the active milestone, starting with priority `p0`.
2. Keep each change small and focused on one concern; record relevant design decisions in
   [DECISIONS.md](DECISIONS.md).
3. Use fakes only in tests. Automated tests never touch the real Mac, network, microphone or
   installed apps. Run the suite with `.venv/bin/python -m pytest -q`.
4. Mark a milestone item complete only when its acceptance criteria hold and any measured number is
   recorded with its conditions.
5. Keep the safety gate in `runtime/safety.py` authoritative: sending, deleting, paying, password
   fields and terminal actions are confirmed by runtime rules, never by a model. Keep local
   defaults fail closed, avoid telemetry, and keep private apps and sites on the Mac.

## Measured baseline

The latest recorded live runs were made on 18 December 2026 on an M3 Pro, with Chrome as the
default browser, outside full screen, and one Spanish voice for the spoken command set.

| Battery | Result | Time |
|---|---|---|
| 50 spoken commands (Spanish) | 49/50; 50% no model, 8% planner | First action: 191 ms median, 414 ms p90 |
| App tasks (36) | Spanish 35/36, English 36/36 | 3.0 s median |
| Web tasks (54) | Spanish 53/54, English 51/54 | 2.4 s and 2.2 s median |
| Vision tasks with looking enabled (36) | Spanish 33/36, English 32/36 | 1.3 s median |
| Difficult interfaces (28, Spanish) | 9, 12, 8 and 12 across repeated runs of the same code | 3.5 to 3.9 s median |
| Background tasks (13, Spanish) | 11/13 with Finder tasks before browser tasks; 9/13 in task order | 0.9 s median |
| Local selector decision | 100.7 ms; 56% reading the prompt, 39% writing the answer | Not applicable |
| Repeat until told to stop | 5 scrolls in 5.1 s, stopped by the stop signal | 5.1 s total |

These numbers are a baseline, not release evidence. The vision results used the non-default
looking setting, and interface results varied by several tasks on identical code. Changes made
after that date have not been re-validated with new live accuracy, latency, memory or release
measurements. Re-run the batteries and follow [VALIDATION.md](VALIDATION.md) and
[BENCHMARKS.md](BENCHMARKS.md) before publishing numbers or changing time and cost ceilings. The
latest recorded results are in [CHANGELOG.md](CHANGELOG.md).

## Milestones

### M0: Reliable core (target 2026-12-31)

Goal: Freefall never acts after a stop, approvals match the exact action, local privacy defaults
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
| core/privacy | Planner backend contract and opt-in user subscription fallback, kept legal-safe | p1 |
| core/speed | Multi-step task loop with one round trip per task and content reading | p1 |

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
| trust | Guided "show me how" mode, shadow learning and opt-in local memory | p2 |
| platform | Optional worker hive/swarm protocol and Linux prototype | p2 |

## Recommended order now

1. Re-verify the reliability baseline in the installed app and define targets before optimizing.
2. Run the complete live Mac suite and publish real numbers with their conditions and caveats.
3. Connect accessibility tree diffs, evaluate local screen vision and complete human control.
4. Freeze cross-platform contracts and implement the Windows and Linux backends.

## License and credits

Freefall is distributed under the Apache License 2.0 in [LICENSE](../LICENSE). Preserved MIT
notices are in [LICENSE-MIT](../LICENSE-MIT). Vendored third-party code in `vendor/` is kept
unchanged and under its own licenses. Third-party code, model, font and attribution notices,
including required model redistribution terms, are recorded in
[THIRD_PARTY.md](THIRD_PARTY.md) and must be preserved and kept current. Only permissive licenses
are accepted for core code, models and data.
