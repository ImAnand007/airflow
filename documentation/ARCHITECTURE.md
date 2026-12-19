# Architecture and repository map

This document explains how Freefall is laid out today, what each folder does, and the planned
shape of the cross-platform work. Product decisions are in [STARTUP.md](STARTUP.md); the
measurements are in [RESEARCH.md](RESEARCH.md).

## Main flow

```
mic -> transcription/ (partial transcripts) -> runtime/live.py (LiveCommand)
        -> runtime/fast.py (Router: rules, no model) -> action lines
        -> action/ (prefilter + small model, for what the rules cannot do) -> action lines
        -> runtime/vision.py (window text from pixels, when the tree has nothing) -> action lines
        -> runtime/planner.py (cloud planner, or local server, only what is left) -> action lines
        -> runtime/executor.py (Executor: macOS Accessibility) -> runtime/safety.py (confirmation gate)
```

The contract between every decider and the executor is `runtime/actions.py` (`Action` and action
lines). The screen contract is `runtime/axtree.py` (`Snapshot` and `Element`). Whatever picks the
next action, execution and the confirmation gate stay on the Mac.

## Repository layout

| Folder | What it is | Notes |
|---|---|---|
| `runtime/` | Core agent: live loop, rules, accessibility tree, executor, safety, memory, planner, permissions, vision and overlay bridge | Main package. macOS-specific code still lives here (executor, tree, vision, apps, keys); `runtime/host/` holds the platform protocols and the macOS host. |
| `action/` | Local selector: multilingual prefilter, prompt, output validation, MLX selector and trigger | Trigger weights are loaded from `action/weights/`. |
| `transcription/` | Streaming speech recognition (Parakeet MLX, Moonshine/Earlybird, language identification, second pass) | Models are downloaded to `models/`. |
| `desktop/application/` | macOS menu bar app (controller and menu) | Desktop UI. |
| `desktop/overlay/` | On-screen overlay (drawings, rings, arrows) and its client | Runs as a separate process. |
| `clients/macos/` | Native macOS client in Swift: menu bar app, settings, overlay and setup | Talks to the core over the JSON-lines protocol. |
| `protocol/` | Core-client wire protocol schema and shared fixtures | Read by the core tests and every client's tests. |
| `site/` | Project website source | |
| `media/` | First-run onboarding clip source | Rendered clips are copied into the client and site. |
| `data/` | Versioned data: language packs (`lang/`), sites, apps, safety rules, prompts and splits | Contains no user data. |
| `training/` | Data generation, training and evaluation for the selector, prefilter and trigger | `training/remote/` runs on rented GPUs. |
| `benchmark/` | End-to-end benchmark and human voice recording | Outputs go to `benchmark/out/` (ignored). |
| `tools/scripts/` | Model installation, local brain and remote pod scripts | |
| `tools/packaging/` | App build (`build_app.py`) and native launcher | Signed installers per operating system are future work. |
| `vendor/` | Third-party code vendored unchanged | Own licenses and notices; see [THIRD_PARTY.md](THIRD_PARTY.md). |
| `tests/` | Suite with fakes only (no real Mac, network, microphone or apps) | `.venv/bin/python -m pytest -q` |
| `documentation/` | Working documentation, strategy, audits and decisions | See [README.md](README.md). |

## Platform boundary and planned work

`runtime/host/` is the operating-system boundary. `runtime/host/base.py` defines one
`typing.Protocol` per capability (screen reader, input, apps, browser, guards, pixels, clipboard,
permissions, secrets and audio), `runtime/host/schema.py` ties them into the `Host` object, and
`runtime/host/mac.py` is the only implementation today. There is no speech protocol or speech
output in the host: speech recognition uses the streaming backend interface in
`transcription/base.py`, and answers are text only. Engine modules must not import macOS
frameworks, MLX or torch when imported. Windows (UI Automation) and Linux (AT-SPI2) hosts are future
work; the porting plan and the remaining modules to move behind the boundary are in
[PORTING.md](PORTING.md).

Not in the repository yet:

- `routes/`: versioned local routines with recorder, compiler, runner, healer and store. A
  `RouteRunner` will execute a versioned route and verify the effect of each step, without a VLM
  except on deviation.
- An optional worker swarm where a `Machine` is a local host or a VM, Xvfb or sandbox instance.
- A separate paid edition under `proprietary/` with its own license.

## Cloud consent, history and local secrets

Cloud planning is opt-in and off by default (`runtime/cloud.py`,
`runtime/intelligence/connection.py`). `FREEFALL_CLOUD` decides first (`1`, `true`, `yes`, `on`,
`auto` enable; `0`, `false`, `no`, `off` disable), then the saved `"cloud"` choice, then naming an
account (except `none` and unknown values). An explicit `"cloud": false` keeps planning local even
with a named account or a stored key. The terminal `auto` account needs `OPENROUTER_API_KEY` in
Freefall's keychain entry, the Mac app requires an explicit account choice, and automatic escalation
also requires the trained local selector.

In `cloud_sees: content` (the default), a non-private request carries the transcript, app and
address, window title, elements, visible text, non-secret field values and prior action lines with
their arguments (except a successful `copy` result); on long tasks above 80 lines, history is
bounded to the first 6 and last 74 lines with a marker for omitted actions. In
`cloud_sees: controls`, the element list is reduced to ids, kinds, flags, safe control labels and
menu items with a shortcut, `read` returns no page text and no picture is sent; prior action
history is reduced by `runtime/historyprivacy.py` to action verbs with element ids (both ids for a
drag) and exact runtime hints, dropping arguments, outcomes, drag effects and malformed or
unrecognized lines. Private apps and sites withhold their content, and leading action lines from
before or during them stay hidden (`runtime/privacy.py`, `runtime/session.py`).

Spoken passwords are masked to `{secret.N}` before any rule, model, report or log sees them
(`runtime/me.py`, `runtime/live.py`, `runtime/service.py`) and are typed only into password fields
with the usual confirmation. Values from `me.yaml` of four or more characters and spoken passwords
are replaced with placeholders before a cloud request leaves. Credential controls, card-like
numbers and sensitive phrases block local OCR and screen capture for looking, including text visible
only in the pixels; in `content` mode, ordinary window text is not filtered for card-like numbers or
sensitive phrases.

## Looking at the screen: one picture per turn

Everything runs on control names without a picture unless looking is on. Looking is off by default
(`data/fast.yaml: look.enabled`); a saved choice in the app wins, and `FREEFALL_LOOK=1` or `0`
overrides both for one run (`runtime/look.py`, `runtime/preferences.py`).
A vision-capable API or gateway planner (`key`, `gemini`, or `vercel`) can receive one picture on
a turn when looking is on, cloud planning is enabled by consent, and `cloud_sees` is `content`, at
most 16 per request shared with sight drafts. Subscription CLI planners (`claude`, `chatgpt`) are
text-only; a local planner, dry runs, and `cloud_sees: controls` never receive a picture. A picture
is taken when what is in front has no names inside (the drawing surface of a page, a window that is
a single image, or a window that describes almost nothing about itself), when the planner asks with
the `look` line, or on the turn after a click on a point. It is taken while the person is still
speaking, on its own thread, only when the app is watched and not private, and used only if the app
has reported no change since; otherwise it is taken in the turn that needs it (`runtime/live.py`,
`runtime/session.py`). Capture is refused for private apps and sites (the built-in list and the
user's own), credential controls, card-like numbers or sensitive phrases (including text visible
only in the pixels), and when the exact foreground app, window or document changes; consent is
checked again, and the exact app, window and document are verified before capture and before each
single-use send. Revoking consent blocks capture and sending (`runtime/look.py`,
`runtime/picturebudget.py`, `runtime/picturescreen.py`). The picture shows that surface or the whole
window, one pixel per point, with red rulers on the top and left edges that count points from the
top-left corner and a faint line every 50 points. The planner acts on a point with `press #N x y`,
`open #N x y`, `menu #N x y` or `drag #N x1 y1 x2 y2` (`runtime/look.py`, `runtime/executor.py`).
Unless overridden, a picture turn uses the planner's own model: an active escalation does not apply
to it, and on OpenRouter `FREEFALL_LOOK_MODEL` or `look.model` (or an authorized visual route) can
choose another model (`runtime/look.py`, `runtime/planner.py`).

A turn that can only be seen (one clause about a surface with no names, not a task) receives the
short instructions in `data/prompts/sight.txt` and, from the tree, only what the picture shows.
Any other turn with a picture receives the planner's full instructions (`runtime/session.py`,
`runtime/planner.py`). A click or drag on a point has no control name to judge it by, so the safety
rules judge it with what is read on this Mac at that point (`runtime/pointrules.py`, using
`runtime/pointwords.py` and `runtime/surfacewords.py`): a fresh capture of the window is read in a
region of 240 x 84 points around the point at the accurate recognition level, using every text
found or the accessibility name when there are no words; a drag is judged at its destination (and a
drag that ends where it began is judged as a click). Unreadable or unnamed points ask before acting,
including on a page's own drawing surface; ambiguous or out-of-window points are refused, and after
a yes the point is read again and the action is not carried out if it changed. A drawing surface is
never acted on without a point.

## Conventions

- Python 3.12+, type hints, small functions, short docstrings on public functions and comments
  only when they explain a non-obvious reason (see [CODE.md](CODE.md)). No dead code, TODOs or
  placeholders.
- Words and patterns per language live in `data/lang/<code>.yaml` with both `es` and `en` complete
  (Rioplatense voseo and infinitives included).
- Data leaves the machine only through an explicitly consented cloud planner; a screen picture
  also requires looking, `cloud_sees: content`, and a vision-capable API or gateway planner. There
  is no telemetry.
- Sending, deleting, paying, typing into password fields and terminals are decided by
  `runtime/safety.py`, never by a model. Confirmation and every execution stay local.
- Tests always use fakes; no new dependencies without approval.
