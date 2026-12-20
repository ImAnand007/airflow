# Architecture and repository map

This document explains how Freefall is laid out today, what each folder does, and the platform
boundary. Product decisions are in [DECISIONS.md](DECISIONS.md), measurements are in
[RESEARCH.md](RESEARCH.md), and the cross-platform plan is in [PORTING.md](PORTING.md).

## Main flow

```
mic -> transcription/ (partial transcripts) -> runtime/live.py (LiveCommand)
        -> runtime/fast.py (Router: rules, no model) -> action lines
        -> action/ (prefilter + small model, for what the rules cannot do) -> action lines
        -> runtime/vision.py (local OCR or pointer model, when the tree has nothing) -> action lines
        -> runtime/planner.py (consented cloud planner or local server, only what is left) -> action lines
        -> runtime/executor.py (Executor: accessibility actions) -> runtime/safety.py (confirmation gate)
```

The contract between every decider and the executor is `runtime/actions.py` (`Action` and action
lines). The screen contract is `runtime/snapshot.py` (`Snapshot` and `Element`), re-exported by
`runtime/axtree.py`, whose accessibility read stays Mac-only. Whatever picks the next action,
execution and the confirmation gate stay on the Mac; OS calls use `runtime/host/` or seams below.

## Repository layout

| Folder | What it is | Notes |
|---|---|---|
| `runtime/` | Core agent: live loop, rules, accessibility tree, executor, safety, memory, planner, permissions, vision, capture gating and overlay bridge | Main package. Platform protocols and the macOS adapter are in `runtime/host/`; macOS imports left outside it are listed under Platform boundary. |
| `action/` | Local selector: multilingual prefilter, prompt, output validation, MLX selector and trigger | The trigger reads `action/weights/trigger.npz` when present; trained weights are not committed. |
| `transcription/` | Streaming speech recognition via `transcription/base.py`, language identification and second pass. Answers are text only. | Packed model folders live under `models/` in a checkout or in Freefall's app-support folder. The runtime trusts a non-empty packed `models/<name>` folder as is; fetched packs must match the file sizes in `data/models.lock.json`, and each download is checked for size and SHA-256 before being kept. `transcription/local.py` `cached_model` resolves optional speech models from a complete `models/<slug>` folder in Freefall's models root (`~/Library/Application Support/Freefall/models`, or `FREEFALL_MODELS`) before falling back to the existing local-only Hugging Face cache; public speech weights are not shipped. The release manifest (`data/models.release.json`) is separate. |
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
| `tools/packaging/` | macOS app bundle, native launcher, runtime and core archives, signing, notarization and disk image tools | Other operating systems are not implemented. |
| `vendor/` | Third-party code vendored unchanged | Own licenses and notices; see [THIRD_PARTY.md](THIRD_PARTY.md). |
| `tests/` | Suite with fakes only (no real Mac, network, microphone or apps) | `.venv/bin/python -m pytest -q` |
| `documentation/` | Working documentation, strategy, audits and decisions | See [README.md](README.md). |

## Platform boundary

`runtime/host/base.py` defines one protocol per system capability. `runtime/host/schema.py` assembles
them into `Host`. The package loads `runtime/host/mac.py` on Darwin and raises `NotImplementedError`
on Windows and Linux. See [PORTING.md](PORTING.md) for the remaining work.

Parakeet uses `transcription/stationary.py` to filter sustained white noise and pure tones before
decoding commands. Raw transcription and stop detection keep the unfiltered stream.
`transcription/parakeet_stream.py` preserves timing and audio within a rolling buffer. Synthetic tests
show that very brief syllables buried in noise may be missed. `TokenIndex` indexes only fixed vocabulary.
Streams detach window labels after each decode. `runtime/model_lifecycle.py` coordinates warm-up and release.

`runtime/host/levels.py` holds the framework-free recognition-level policy (`ui`, `fast`,
`accurate`, their label protocols and `recognize_levels`), re-exported by
`runtime/host/recognition.py`; host interfaces import it without loading the macOS recognition
adapter. `runtime/host/window_script.py` owns browser-window scripting: it builds AppleScript for
current-tab navigation and Chromium loading checks, runs scripts through `/usr/bin/osascript` with
an injectable runner and timeout, and resolves the browser scripting kind from `data/fast.yaml`
with lazy Foundation; `runtime/executor.py` uses it for browser navigation and background tab
loading. `runtime/host/dialog.py` is the macOS confirmation presenter: it passes the question and
language-pack labels as arguments to a fixed `osascript` script, takes an injectable runner, and
fails closed unless the exact explicit approval is returned. `runtime/safety.py` holds the
deterministic risk rules, `Confirmer` protocol and stop flag, with no platform call.

`host.Guards` builds the double-Escape stop watcher, takeover watcher, hold key and secure-input
query; `runtime/guards.py` installs the stop and takeover watchers through it and refuses execution
if either cannot start or loses health. `runtime/activation.py` keeps hold, wake and always
settings, press state and wake phrases portable. The macOS event bridge, event taps and hold
bridge are in `runtime/host/events.py`, `runtime/host/taps.py` and `runtime/host/hold.py`.
`runtime/keys.py`, `runtime/layout.py` and `runtime/scroll.py` use injectable event, layout and
wheel bridges; the macOS Carbon keyboard adapter is `runtime/host/carbon.py`, and `host.Input` is
implemented in `runtime/host/mac.py`.

Portable logic imports no macOS framework, MLX or torch at module load time, and tests pass
fakes through the interfaces instead of mocking modules. The core command path (`runtime/live.py`,
`runtime/session.py`, `runtime/service.py`, `runtime/server.py`, `runtime/fast.py`,
`runtime/listening.py`) reaches platform work through `runtime/host/` or the seams below and
imports no platform framework. Portable modules also include the action, language-pack and
listening logic (`runtime/actions.py`, `runtime/lang.py`, `runtime/pack.py`), the deterministic
safety and guard policy (`runtime/safety.py`, `runtime/guards.py`, `runtime/activation.py`), the
capture-gating and picture modules (`runtime/picturebudget.py`, `runtime/picturescreen.py`,
`runtime/localcapture.py`, `runtime/look.py`, `runtime/pictureencoding.py`), the crop geometry and
recognition policy (`runtime/host/crop.py`, `runtime/host/levels.py`; `the_focused` in
`runtime/host/recognition.py`), the pure grounding helpers (`runtime/coordinates.py`,
`runtime/ground.py`), the memory store and policy (`runtime/memory.py`, `runtime/mem.py`,
`runtime/capacity.py`; default paths, the physical-memory probe and MLX hooks stay
platform-specific), and the keyboard helpers with injectable event and layout providers
(`runtime/keys.py`, `runtime/layout.py`, `runtime/host/events.py`).

`runtime/permissions.py` keeps injectable checks and askers with `True`, `False` or `None` status;
unknown is never treated as granted, and `missing` lists only names known to be missing. Its macOS
framework calls and System Settings panes stay lazy behind `host.Permissions`.
`runtime/vision.py`, `runtime/pointwords.py` and `runtime/surfacewords.py` import cleanly and
take injected capture and OCR functions; their default backends are served by
`runtime/host/recognition.py` and `runtime/host/crop.py`.
`tests/system/test_host.py`, `tests/system/test_host_levels.py`, `tests/safety/test_host_dialog.py` and
`tests/protocol/test_host_contract.py` check framework-free imports, neutral recognition levels,
fail-closed confirmation behavior and the typed host contract.

macOS imports remain lazy inside the platform modules under `runtime/host/` (`mac.py`,
`recognition.py`, `window_script.py`, `events.py`, `taps.py`, `hold.py`, `carbon.py`, `crop.py`,
`pointer.py`, `text.py`, `dialog.py`) and, until they move behind the host, in the modules that
still call platform APIs directly: `runtime/axtree.py` and `runtime/executor.py` (accessibility,
AppKit, Foundation, `open`; browser scripts go through `runtime/host/window_script.py`),
`runtime/keys.py` and `runtime/layout.py` (lazy Foundation locale lookups and ANSI keycodes; the
Carbon adapter is `runtime/host/carbon.py`), `runtime/scroll.py` (Quartz wheel and
`AXScrollToVisible`), `runtime/secure.py` (Carbon secure-input state and `defaults`),
`runtime/apps.py`, `runtime/permissions.py`, `runtime/secrets.py`, `runtime/clipboard.py`,
`runtime/target.py`, `runtime/mac_windows.py`, `runtime/ready.py` (accessibility notifications),
`runtime/pixels.py`, the AX helpers in `runtime/backgroundedit.py` and `runtime/finderguard.py`,
the default graphics in `runtime/host/crop.py`, `runtime/pointermodel.py`'s optional torch pointer
backend and `runtime/pointwords.py`'s AX fallback hit test. The rest of `runtime/` consumes these
through plain data and fakes.

## Module seams and responsibilities

### Spoken application names

Parakeet produces a transcript and word confidence. Its biased TDT decoder reads the token,
duration and confidence together at each step. For an exact installed name, a high minimum token
confidence prevents fragmentation alone from triggering a retry.

For a single uncertain launch, `runtime/pronunciation.py` groups installed names by bundle path.
When memory policy allows it and the local Cohere model supports the language on MLX,
`transcription/likelihood.py` scores the original transcript and up to six alternatives against one
encoding of the same audio. The scores are sequence log likelihoods. Close alternatives, weak
evidence or a discarded qualifier trigger clarification. An unavailable scorer leaves the previous
hearing path in place. The router rechecks the selected name before normal execution and safety
checks. The catalog never supplies a verb.

When the first transcript misses the verb, a second whole-sentence hearing can still recover
the name. A fused opening must begin with a complete verb from the language pack. Recovery
requires strong acoustic separation, spelling support and a single verified application launch.
If the recognizer attached part of a name to the verb, both word boundaries compete in the
same scoring pass. A single-word name with a conflicting ending needs strong absolute evidence,
a clear lead over alternatives and a score close to or above the original transcript.
The acoustic encoder output is shared only inside that hearing and cleared on exit. For rare
spellings, a wider likelihood deficit is allowed only when the spelling and acoustic rankings
agree on a distinct winner. A common prefix alone cannot override an incompatible ending.
A spaced site alias and its compact spelling can refer to the same installed application only
when both site entries have the same address.

### Vision frame gating

- `runtime/picturebudget.py` binds a picture to a complete, non-private read (`PictureContext`:
  process, bundle id, window, document binding and content hash), rejects missing or inconsistent
  identity, and enforces the shared `PictureBudget` (at most 16 pictures per request).
  `recheck_before_sending` reapplies the checks on a fresh read.
- `runtime/picturescreen.py` gates a captured frame. `PictureScreen.capture` resolves the exact
  foreground app, accessibility binding, window number and frame through `host.Pixels`, captures
  only that window number, and requires the same selection before and after the grab. It refuses
  hosts without exact-window capture. `is_safe_text` runs accurate and fast OCR on the captured
  image and discards unreadable or sensitive labels; `grab` combines capture, safe-text and
  consent checks before returning a frame.
- `runtime/localcapture.py` binds a local capture to a snapshot's process and bundle id, requires
  the verified window number through `PictureScreen`, and lets `runtime/vision.py` recheck
  `is_current` after OCR or pointing. A changed focus, binding, window number or frame rejects
  the result.
- `runtime/look.py` owns `PictureRequest`: consent, budget reservation, capture, and single-use
  `ok_to_send` verification at the planner boundary. `runtime/pictureencoding.py` crops, draws
  rulers and encodes the JPEG; `runtime/ocrprivacy.py` detects sensitive readings;
  `runtime/seencheck.py` verifies that a seen target has a finite, positive frame and fresh words
  under its point before dispatch.

### Memory

Two modules share the word and have different jobs:

- `runtime/memory.py` stores per-language user-taught aliases (`memory.json`, versioned, atomic
  writes, `FREEFALL_MEMORY` or app-support default). It accepts only `open_app`, `open_url` and
  `open_path` lines, keeps only folded names, destination lines, counts and timestamps, and
  receives the resolver as a parameter instead of importing the router. Portable apart from the
  default path in `runtime/support.py`.
- `runtime/mem.py` holds the model memory policy: MLX buffer-cache limit (applied once, with a
  lazy `mlx` import), prefilter device, idle-release timer (`IdleRelease` with injectable clock
  and timer) and concurrent-load flag. `runtime/capacity.py` decides the physical-memory tier
  that gates optional pointer, second-hearing and whole-sentence models; tests can inject a byte
  count.

### Keyboard and input injection

- `runtime/host/events.py` is the injectable input bridge for Quartz-style keyboard and mouse
  events: `use_keyboard(keyboard, pause)` selects a bridge and clock for tests, and the default
  resolves `Quartz` lazily on first use. It tags Freefall events with a magic user-data field,
  tracks keys, modifiers and mouse buttons the agent still holds, routes events to the session
  tap, hardware tap or target pid, and exposes pointer position, idle time, release and media
  keys (AppKit imported lazily).
- `runtime/keys.py` builds on `events`: parses combos, chooses layout strokes, types in chunks or
  physical key strokes for hardware apps, clicks, glides and drags while checking `should_stop`,
  and releases only inputs it owns. It reads locale settings from Foundation lazily.
- `runtime/layout.py` maps characters to keycodes and modifiers: US keycodes and a non-darwin
  fallback keymap, with an injectable `KeyboardLayout` (`use`) and the macOS Carbon adapter in
  `runtime/host/carbon.py`, which loads Carbon through ctypes only when used on darwin.
  `runtime/scroll.py` injects an events object (`Scroller`), defaulting to lazy Quartz wheel
  events through `runtime/keys.py`.
- `runtime/host/mac.py` (`_MacInput`) adapts these for the `Input` host protocol.

### Capture and recognition injection

- `runtime/host/recognition.py` is the macOS capture and OCR backend. Its framework imports
  (Quartz, ApplicationServices, Vision, AppKit) are lazy inside functions. `use_screen_access`
  installs a one-way denial gate checked before availability checks, window lookups and capture,
  so tests and a revoked permission fail closed without loading frameworks. `runtime/host/levels.py`
  holds the pure policy (`ui` tries fast then accurate, `fast` and `accurate` run alone, any other
  level raises) and label protocols, re-exported by `recognition.py`;
  `recognize_lines` takes an injected decoder and reader; `the_focused` is pure selection logic.
- `runtime/vision.py` exposes `augment` and `point_at` with injectable `grab`, `read`, `allowed`,
  `reader`, `locate`, `nameless` and `prepare`; when the default grab is selected it goes through
  `localcapture` gating. `runtime/pointermodel.py` owns pointer-model selection and profile and
  loads torch and transformers lazily and only from local files; `runtime/pointerimage.py`
  prepares and resizes the picture through the host's pixels.
- `runtime/pixels.py` validates a window number in `grab_window(window_number, graphics)` and
  takes a `WindowGraphics` adapter; its crop and RGB helpers import Quartz lazily.
  `runtime/host/crop.py` has pure frame clipping and point-to-pixel geometry with an injectable
  `Graphics` protocol; only the default `_QuartzGraphics` and `blank_image` use Quartz.
  `runtime/host/pointer.py` wraps the same idea in `PictureBuilder(graphics)`.
- `runtime/screencache.py` keeps a read only while its injected observer reports no change and
  its clock is within the age limit; `use_observer` swaps the observer factory (default
  `runtime/ready.Observer`, which uses accessibility notifications lazily).
  `runtime/surfacewords.py` and `runtime/pointwords.py` accept injected grab, read and allowed
  functions for local OCR at a point.

### Smaller seams

- `runtime/snapshot.py` defines the portable `Snapshot` and `Element` schema, `quote_field` and the
  escaped text/private forms; `runtime/axtree.py` re-exports them and owns the Mac-only AX read.
- `runtime/site_catalog.py` and `runtime/site_urls.py` own site data and URL building: the
  catalogue loads `data/fast.yaml` and `data/sites.yaml` once into folded site names, search and
  player tables, private host and bundle indexes, browser apps, host-to-site map and search roots;
  `site_urls` derives site search, people, handle, sort, fact and player key helpers from those
  tables. `runtime/fast.py` re-exports both.
- `runtime/searchgrammar.py` is pure: it takes a language `_Pack`, folded and raw tokens and
  `SearchRoots`, and returns match lengths, intents, site mentions, sort order and split decisions.
- `runtime/reconcile.py` is pure: it compares final `Step` entries with `FiredClauses` (fired line,
  words, whether the brain acted) and returns misfires plus `released_clause` or `should_halt`.
- `runtime/wiretypes.py` holds frozen protocol records, allowed values and `MAX_RECORD_BYTES`;
  `runtime/wire.py` validates and encodes JSON lines per `protocol/freefall-protocol.v1.json`.
- `runtime/privatelog.py` appends a JSON payload as one JSONL row per path under owner-only modes
  and rotation (`LOG_MAX_BYTES`, `LOG_BACKUPS`), rejecting unsafe paths, links and owners.

## Cloud consent, history and local secrets

Cloud planning is opt-in and off by default (`runtime/cloud.py`,
`runtime/intelligence/connection.py`). `FREEFALL_CLOUD` decides first (`1`, `true`, `yes`, `on`,
`auto` enable; `0`, `false`, `no`, `off` disable), then the saved `"cloud"` choice, then naming an
account (except `none` and unknown values). An explicit `"cloud": false` keeps planning local even
with a named account or a stored key. The terminal `auto` account needs `OPENROUTER_API_KEY` in
Freefall's keychain entry, the Mac app requires an explicit account choice, and automatic escalation
also requires the trained local selector.

For multi-step requests routed as tasks, `runtime/live.py` passes an automatic turn allowance
to the session. At the initial boundary, an observed new effect can earn one more decision.
An explicit numeric limit takes precedence over the planner's `long` directive. Elapsed time,
spend and action limits apply throughout. A repeated action cycle or missing field readback
can stop the task even when turns remain.

`runtime/snapshot.py` defines the visible part of a screen for both full prompts and deltas.
`runtime/treediff.py` pairs duplicate labels by occurrence. Execution separately checks identity,
including handles and changed control states. A coordinate action needs fresh planning after
a screen revision.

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
(`data/fast.yaml: look.enabled`); a saved choice in the app wins, and `FREEFALL_LOOK=1` turns it
on (any other value turns it off) for one run (`runtime/look.py`, `runtime/preferences.py`).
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
