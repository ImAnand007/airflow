# Architecture and repository map

This document explains how Airflow is laid out today, what each folder does, and the platform
boundary. Product decisions are in [DECISIONS.md](DECISIONS.md), measurements are in
[RESEARCH.md](RESEARCH.md), and the cross-platform plan is in [PORTING.md](PORTING.md).

## Main flow

```
mic -> transcription/ (partial transcripts) -> runtime/live.py (LiveCommand)
        -> runtime/fast.py (Router: rules, no model) -> action lines
        -> action/ (prefilter + small model, for what the rules cannot do) -> action lines
        -> runtime/vision.py (local OCR or pointer model, when the tree has nothing) -> action lines
        -> runtime/planner.py (consented cloud planner or local server, only what is left) -> action lines
        -> runtime/executor.py (Executor: accessibility actions) -> runtime/safety.py (risk classification)

mic -> runtime/realtime/ (live conversation: Gemini Live or OpenAI Realtime)
        -> runtime/realtime/agent.py (tools: act, find, check, say, mark, task) -> action lines
        -> runtime/realtime/task.py (a delegated long task, on a worker thread) -> the cloud planner
        -> runtime/executor.py (Executor) -> runtime/safety.py (risk classification)
```

The contract between every decider and the executor is `runtime/actions.py` (`Action` and action
lines). The screen contract is `runtime/snapshot.py` (`Snapshot` and `Element`), re-exported by
`runtime/axtree.py`, whose accessibility read stays Mac-only. Whatever picks the next action,
execution and the risk classification stay on the Mac; OS calls use `runtime/host/` or seams below.
A line can save the document in front to a path (`save "~/Documents/note.txt"`, driven through the
app's own save-as panel in `runtime/savepanel.py`) or open a page in a new tab
(`open_url "https://..." tab`); both are ordinary lines the executor carries out.

A request the rules do not fully resolve goes to the planner whole, as one task: a task phrase, an
activity, or a request of several clauses the rules do not all resolve is planned in one step rather
than clause by clause, and the place it started (app and window) travels with it so words like
"here" and "this" have a referent (`runtime/live.py: _plans_whole`, `runtime/request.py: origin_line`).
A single command the rules can decide still runs by the rules, and a command the local selector
answers still does not pay for a planner call. In an editor of a page whose work is only drawn, such as
a slide or a sheet (`runtime/drawndocument.py: is_drawn_work`), the only names are those of the tools around it, so with
a planner behind it the selector keeps a command there only when the tool it chose has every word that was said, apart
from the words that say to use a tool and the text to write (`action/naming.py`).

Around the planner loop, three advisory pieces never decide an action on their own:
`runtime/judging/` asks `runtime/judge/` whether a declared task is finished and whether an early
finish is certain; `runtime/background/`
delivers an action inside a window that is not in front; `runtime/frames/` prepares the picture a
turn carries. Guide mode (`runtime/guide/`) uses the same planner and refuses every action that
changes the Mac.

When the rules resolve a search on their own, its page opens at once while the judge is asked, in
parallel, whether the request wants more than the page (a choice, a recommendation, a comparison or
an answer); a yes continues the same request as a cloud task (`runtime/outcome.py`). A turn's tier
follows the account and the request: a command and a task are both planned on the account's fast
model, on every route including a turn with a picture, and the account's balanced model is the
stuck-task recovery only (`runtime/intelligence/`).

## Repository layout

| Folder | What it is | Notes |
|---|---|---|
| `runtime/` | Core agent: live loop, rules, accessibility tree, executor, safety, memory, planner, permissions, vision, capture gating and overlay bridge | Main package. Platform protocols and the macOS adapter are in `runtime/host/`; macOS imports left outside it are listed under Platform boundary. |
| `runtime/frames/` | The picture a turn carries: change gate, encoder, policy and frame cache | `tools/checks/frames.py` prints its offline timings; `runtime/realtime/pictures.py` uses it. |
| `runtime/closer/` | The part of a picture that the planner asked to see larger | Cut from the same checked capture. |
| `runtime/files/` | Work on the person's files by path: names, folders, copies, the trash and what is in a folder | Through the host's `Files` capability; nothing is replaced or erased. |
| `runtime/judge/` | Typed questions to a fast model, the native Messages client and the deterministic local judge | Q&A in `data/prompts/judge.yaml`; a model that rejects a picture is asked without one. |
| `runtime/judging/` | The session's one judge desk: completion and early completion, with the thresholds of `data/fast.yaml: judge` | Advisory; it never classifies risk. |
| `runtime/providers/` | The vendors of `data/providers.yaml`: registry, `vendor:model` spec, discovery, the generic chat brain and the native Anthropic Messages brain | Request quirks are data; a vendor is one entry in the YAML. |
| `runtime/background/` | Delivery inside the target process: accessibility action first, then events posted to that process, each with a read-back | Operations are `press`, type, scroll and key combo; system shortcuts are refused. |
| `runtime/realtime/` | Live conversation: agent with tools, target resolver, barge-in, pacing, Gemini Live and OpenAI Realtime backends | Uses `runtime/host/websocket.py`; pictures come from `runtime/realtime/pictures.py`. |
| `runtime/guide/` | Guide mode: request detection, the verbs that only show something, numbered steps | Prompt in `data/prompts/guide.txt`, verbs in `data/guide.yaml`. |
| `runtime/appnotes/` | The user's standing preferences per app, stored in `app-notes.json` and given to a planner that reads notes | Kept by voice ("no, always save it in Downloads") or with `python -m runtime.appnotes`. |
| `runtime/mcp/` | Model Context Protocol server over JSON-RPC on standard input and output | See [MCP.md](MCP.md). |
| `action/` | Local selector: multilingual prefilter, prompt, output validation, MLX selector and trigger | The trigger reads `action/weights/trigger.npz` when present; trained weights are not committed. |
| `transcription/` | Streaming speech recognition via `transcription/base.py`, language identification and second pass. Answers are text only. | Packed model folders live under `models/` in a checkout or in Airflow's app-support folder. The runtime trusts a non-empty packed `models/<name>` folder as is; fetched packs must match the file sizes in `data/models.lock.json`, and each download is checked for size and SHA-256 before being kept. `transcription/local.py` `cached_model` resolves optional speech models from a complete `models/<slug>` folder in Airflow's models root (`~/Library/Application Support/Airflow/models`, or `AIRFLOW_MODELS`) before falling back to the existing local-only Hugging Face cache; public speech weights are not shipped. The release manifest (`data/models.release.json`) is separate. |
| `desktop/application/` | macOS menu bar app (controller and menu) | Desktop UI. |
| `desktop/overlay/` | On-screen overlay (drawings, rings, arrows) and its client | Runs as a separate process. |
| `clients/macos/` | Native macOS client in Swift: menu bar app, settings, overlay and setup | Talks to the core over the JSON-lines protocol. |
| `protocol/` | Core-client wire protocol schema and shared fixtures | Read by the core tests and every client's tests. |
| `site/` | Project website source | |
| `media/` | First-run onboarding clip source | Rendered clips are copied into the client and site. |
| `data/` | Versioned data: language packs (`lang/`), sites, apps, app capabilities, safety rules, prompts and splits | Contains no user data. |
| `training/` | Data generation, training and evaluation for the selector, prefilter and trigger | `training/remote/` runs on rented GPUs. |
| `benchmark/` | End-to-end benchmark, human voice recording, the background witness, `benchmark/speed/` for the loop's own offline cost and `benchmark/learning/` for what learning saves or breaks | Outputs go to `benchmark/out/` (ignored). |
| `tools/scripts/` | Model installation, local brain and remote pod scripts | |
| `tools/checks/` | Repository checks and offline measurements: links, demo, commit subjects, frames, sizes and the development launcher | `python3 tools/checks/links.py`, `.venv/bin/python tools/checks/frames.py`. |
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
loading. `runtime/host/windowid.py` resolves the window manager's id of an accessibility window
through the macOS function, loaded on demand, with a fake able to answer for itself; the app's window
lookup uses it (`runtime/targetwindow.py`). `runtime/host/dialog.py` is the optional macOS confirmation presenter: it passes the question and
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
`runtime/localcapture.py`, `runtime/look.py`, `runtime/pictureencoding.py`), the frame policy and
encoder (`runtime/frames/`), the judge and its desk (`runtime/judge/`, `runtime/judging/`), the
provider registry (`runtime/providers/`), the background delivery strategies (`runtime/background/`;
the wheel fallback in `runtime/background/keys.py` imports Quartz lazily), the live conversation
(`runtime/realtime/`), guide mode (`runtime/guide/`), app notes (`runtime/appnotes/`) and the MCP
server (`runtime/mcp/`), the crop geometry and recognition policy (`runtime/host/crop.py`,
`runtime/host/levels.py`; `the_focused` in `runtime/host/recognition.py`), the pure grounding
helpers (`runtime/coordinates.py`, `runtime/ground.py`), the memory store and policy
(`runtime/memory.py`, `runtime/mem.py`, `runtime/capacity.py`; default paths, the physical-memory
probe and MLX hooks stay platform-specific), and the keyboard helpers with injectable event and
layout providers (`runtime/keys.py`, `runtime/layout.py`, `runtime/host/events.py`).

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
`recognition.py`, `window_script.py`, `windowid.py`, `events.py`, `taps.py`, `hold.py`, `carbon.py`, `crop.py`,
`pointer.py`, `text.py`, `dialog.py`, `speech.py`, `gemini_socket.py`, `websocket.py`) and, until
they move behind the host, in the modules that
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

### Pictures and frames

- `runtime/picturebudget.py` binds a picture to a read (`PictureContext`: process, bundle id,
  window, document binding and content hash), rejects missing or inconsistent identity, and
  enforces the shared `PictureBudget`. The allowance is one picture per turn: it is at least
  `long_task.pictures` (16) and grows with the round budget of a long task
  (`runtime/longtask.py: Budget`). While `look.strict` is on, sensitive content rejects the context;
  while it is off it does not, and `still_matches` compares only the
  process, window and document. `recheck_before_sending` reapplies the checks on a fresh read.
- `runtime/picturescreen.py` gates a captured frame. `PictureScreen.capture` resolves the exact
  foreground app, accessibility binding, window number and frame through `host.Pixels`, captures
  only that window number, and requires the same selection before and after the grab. It refuses
  hosts without exact-window capture. While `look.strict` is on, `is_safe_text` runs accurate and
  fast OCR on the captured image and discards unreadable or sensitive labels; while it is off the
  pixels are not read and the frame is allowed, because the send is still bound to the exact
  window and checked again. `grab` combines capture, safe-text and consent checks before returning
  a frame.
- `runtime/desktopstate/` keeps bounded revisions for focus, window identity, geometry, content,
  dialogs and visual changes. The accessibility observer feeds the same watches used by the read
  cache. A change followed by a reversal still advances its revision. Losing an observer removes
  its authority to validate earlier reads. A host without a working observer uses fresh reads.
  Visual changes alone leave the accessibility cache intact.
- `runtime/perception/` checks visual actions locally. A picture-backed planner turn, a visual
  draft or a live conversation with an eligible window starts a watch. Its clock targets one
  sample every 200 ms (5 FPS) and skips missed deadlines. The watch keeps a grayscale baseline
  (320 pixels on the longest edge) and the largest difference seen at each pixel. No sequence
  of images is stored. A return to the original appearance cannot erase a sampled change.
  These samples never go to the planner and do not consume its picture allowance. Live uploads
  still use the change gate and the one-second pacing limit.
- Before dispatch, a final local sample checks the window and the relevant control, click area,
  focused receiver or drag endpoints. A grayscale difference of at least 12 levels in a checked
  area invalidates the action. Window-only commands check identity. Loss of a running watch,
  consent or the verified window also invalidates dependent actions. The session discards the
  cached picture and requests a fresh plan within its existing budget. Live actions compare the
  resolved target with a fresh accessibility read, stop the batch on failure and expire references.
  When pictures are disabled, live resolution still checks accessibility identity. Sampling can
  miss changes between frames and cannot guarantee that the screen stays still during execution.
- When the window changed since a line was planned, `runtime/perception/meaning.py` reads it again and
  runs the line where it still means the same. A window that also changes during that read is not read
  a second time when `runtime/perception/inplace.py` finds, with a few questions to the app, the same
  control in the same window and document, with the same name, state and frame and nothing over it. A
  line with a risk, an erase or a doubt takes the second read.
- `runtime/localcapture.py` binds a local capture to a snapshot's process and bundle id, requires
  the verified window number through `PictureScreen`, and lets `runtime/vision.py` recheck
  `is_current` after OCR or pointing. A changed focus, binding, window number or frame rejects
  the result.
- `runtime/look.py` owns `PictureRequest`: consent, budget reservation, capture, and single-use
  `ok_to_send` verification at the planner boundary. It reuses the last picture while the app
  reports no change, and `always()` turns the every-turn picture on. No picture is taken while a
  context menu is open: `runtime/roundpicture.py` gives again the one its place was named on, already
  sent in that task, with the place marked. `runtime/pictureencoding.py`
  crops, draws rulers and encodes the JPEG; `runtime/ocrprivacy.py` detects sensitive readings;
  `runtime/seencheck.py` verifies that a seen target has a finite, positive frame and fresh words
  under its point before dispatch.
- `runtime/frames/` prepares the picture of the window when it changes rather than on every read:
  `policy.py` reads `data/fast.yaml: frames` (longest edge, JPEG quality, change threshold,
  heartbeat and a model's own longest edge), `gate.py` compares a coarse grayscale grid and
  keeps a frame on a real change or after the heartbeat, `encode.py` downscales once and encodes
  the JPEG once, and `cache.py` keeps the last frames by process, window and content signature.
  `runtime/realtime/pictures.py` builds the realtime picture from this policy and the same capture
  gate. `tools/checks/frames.py` prints offline timings for the synthetic window sizes; the
  `benchmark/speed` numbers and the frames table are measurements, not promises.

### Memory

Two modules share the word and have different jobs:

- `runtime/memory.py` stores per-language user-taught aliases (`memory.json`, versioned, atomic
  writes, `AIRFLOW_MEMORY` or app-support default). It accepts only `open_app`, `open_url` and
  `open_path` lines, keeps only folded names, destination lines, counts and timestamps, and
  receives the resolver as a parameter instead of importing the router. Portable apart from the
  default path in `runtime/support.py`.
- `runtime/notebook/` keeps successful `read` results for the task. `Notebook` stores up to six
  reads, deduplicated by source and text, with the latest read up to 12000 characters and older
  reads clipped to a 2000-character head and a 50-character tail with an omitted marker, all under
  a 24000-character total cap; `runtime/pagenote.py` escapes title and text once inside a single
  page-text fence. Failed reads are not stored and do not count as evidence. `PageReads` clears prior
  content in controls mode and on a read denial while keeping the denial notice. The session
  clears the notebook when the task ends. The kept
  notes go to later planner rounds, and conversation retraction treats only fenced page notes and
  denial notes as page evidence, not failed reads.
- `runtime/mem.py` holds the model memory policy: MLX buffer-cache limit (applied once, with a
  lazy `mlx` import), prefilter device, idle-release timer (`IdleRelease` with injectable clock
  and timer) and concurrent-load flag. `runtime/capacity.py` decides the physical-memory tier
  that gates optional pointer, second-hearing and whole-sentence models; tests can inject a byte
  count.

### Judge

`runtime/judge/` answers typed questions about what is on screen. `questions.py` reads the
instructions of `data/prompts/judge.yaml`; `structured.py` asks one OpenAI-compatible JSON
request, `messages.py` the same questions in the native Anthropic Messages form and `client.py`
the plain chat request. `local.py` is the deterministic judge: it answers unknown for a predicate
and no for the outcome question, and reads risk only from the local safety rules. `chain.py` holds the time
limit: a primary answer that fails or runs late is replaced by the local one, and each fallback is
counted with its reason (`judge_fallbacks`). `factory.py` builds the judge from the session's
routed planner on the account's fast model: a planner that sees content is asked with its own
endpoint, `judge.model` may name another model on that endpoint or another vendor as
`vendor:model`, the request follows the planner's own option rules (temperature, reasoning and
reply budget), and a planner that sees only controls or a subscription program stays entirely local.
A planner on a server of this Mac is asked on that server, unless `judge.model` names another
vendor. `settings.py` validates the
`judge` block of `data/fast.yaml` (enabled, `timeout_ms` per question, the done, early-done,
addressed and outcome thresholds, the model), and a change of the saved settings rebuilds the judge
without a relaunch (`desk.py`).

`runtime/judging/` is the session's one desk. `core.py` builds the judge once and counts its calls
and milliseconds; `completion.py` asks `task_done` when a declared finish has no goal that can
verify it, and accepts a finish only when the report has no stop, refusal or error, the last action
status is a success (`done`, `dry_run` or `noop`), and no local effect or edit is pending; `early.py`
asks the same question on its own thread while the planner works, and only an answer in time above
the early threshold counts when the report and pending-evidence checks pass and the last action
needs no local readback. `completion.py` reuses that answer, with its own thresholds, while the
snapshot, the picture and the actions are the ones it was given for. The evidence is the
request, the last twenty action lines, the screen as text and the picture of the turn. A judge
answer can add a turn or keep a task open; it never authorizes an action and never enters
`runtime/safety.py`.

### Providers

`data/providers.yaml` is the single list of model vendors. One entry gives the account name the
person chooses (`openrouter` is the existing `key` account), the base URL, the key variable,
whether the endpoint is cloud or loopback, the default model, the wire (`chat` for OpenAI-compatible
chat completions, `anthropic` for the native Messages API), the models path and whether the vendor
reads pictures (`true`, `false` or `unknown`). A second block gives request quirks by model prefix,
resolved by the longest matching prefix: a model that rejects temperature is sent without it, a
model that rejects a request that disables reasoning is sent with a low effort and remembered for
the session once the retry is accepted, and a reasoning model gets a minimum reply budget, because
its reasoning counts against the reply's token limit (`runtime/model_options.py`). A reply cut at
its limit before any action line is an error rather than a silent success (`runtime/completions.py`).
A family that writes every prompt to its cache by itself, and charges for it, is asked to write only the
instructions when the request is a single message (`caches_unasked`).
Adding a vendor is one entry and no code.

`runtime/providers/registry.py` reads that file once. `spec.py` parses `vendor` or `vendor:model`;
`generic.py: ChatProvider` builds a chat brain or the native Anthropic one; `anthropic.py` streams
the Messages API with its own effort and fallback settings, and `thinking.py` gives the fields that
make a model think on the turns that need it; `discovery.py` lists a vendor's models
from memory, from today's copy in the support folder or from its models path; `catalogue.py`,
`program.py`, `claude.py` and `chatgpt.py` build the subscription-program planners and their
pipelines. `runtime/planner.py` is still the chat planner the generic vendors use, and
`runtime/model_options.py` turns a vendor's `vision` mark and the model menu into whether a picture
may be sent. The new vendors, discovery and the native brain are implemented and unit tested with
fakes; live verification against each service is pending.

### Background delivery

`runtime/background/` carries out an action inside the window of a command whose target is behind
another app. A command's target is the app it works in (`runtime/target.py`): the window it reads and
drives is looked up through the app (`runtime/targetwindow.py`, with the exact window number from
`runtime/host/windowid.py`) and rechecked, so a task that opens a tab or a window keeps working in
the same app. `dispatch.py` chooses a strategy per operation: `press.py` uses the control's own
accessibility action (`AXPress`, `AXPick`, `AXConfirm`, `AXIncrement` and the like, and `AXShowMenu` only
for a list of choices: any other control that offers its context menu and no `AXPress` is clicked),
`typing.py` inserts at the caret, and replaces the whole value of a named one-line field or when the
selection covers it, `scroll.py` uses `AXScrollToVisible`, and `keys.py` posts keys, text, a click at a window point or
a wheel turn to the target process only. Every strategy that has a control reads it or its window
back (`verify.py`); a key or a text with no target control is reported as sent but cannot be read
back. A press or write whose native call raised or timed out is reported as accepted and final
instead of being repeated; final outcomes end delivery, except paging keys read back as not moving
the page, which leave the process wheel as the fallback. A press or typing target that is gone ends
there instead of clicking at the frame it used to occupy. A click is posted only when a live hit test
finds the control at its place; otherwise the ordinary press reveals it and checks again. The process
wheel is turned in small steps. A non-final strategy that does not verify is remembered by `capabilities.py` for 60 seconds
(at most 256 entries, keyed only by app, operation and strategy name) and not tried again until it
expires; clearing history forgets these exclusions. A stop before or during delivery returns a
stopped result and runs no fallback (`background/dispatch.py`). `refusals.py` refuses the shortcuts
the system owns, from
`data/fast.yaml: background.system_shortcuts`. `runtime/executor.py` tries this delivery first for
a press, type, scroll or key when the target is behind, and falls back to the ordinary rules (bring
the window forward or fail) only when the previous attempt allows another strategy. `background.enabled` and
`background.bring_forward` are on by default. The strategies are implemented and unit tested with
fake ports, and `runtime/service.py` and `runtime/__main__.py` set `Executor.pid_events`, so a
running command takes this path. Live measurement on the Mac is pending.

Delivery evidence travels in `Result.effect` and `Delivery.effect`. A positive receipt requires a
successful operation and an observed effect. A write compares the field before and after delivery
using the text, selection and caret where available. A match on existing text alone proves
nothing. A partial write stops the sequence. A write that may already have landed ends the
delivery attempt, even if the app has yet to report its effect.

For a verified change in the same window, the next compatible action can skip the settle delay.
It still needs a fresh target check. The fallback waits for a change and confirms it after a quiet
interval, checking for stop between reads. Navigation, switches and dialogs require conservative
checks. The planner still verifies completion. After the last action of a reply, the read that saw the
same window come to rest is the one the next turn is planned on, and after nothing but plain
keys and clicks on a drawn surface the wait counts from the end of the last one, not of the reply
(`runtime/replanwait.py`). Enter and space are not plain keys here: they press a control.

`runtime/focus/` lets compatible actions in one local batch borrow the front for a pinned
process and exact window. A borrow ends at batch exit, after 250 ms idle or after two seconds
total. Dispatch and release share a lock. A synchronous host call can delay release until the
call returns. Stop, user takeover or uncertain window identity prevents further use and
suppresses restoration. The lease never spans a planner round trip.

The macOS client animates a virtual cursor between targets on the same display using the
existing overlay. Reduce Motion snaps it into place. Background delivery leaves the physical
pointer alone. Native mouse gestures retain their own target and cancellation checks.

### Live conversation and spoken output

The `conversation` setting (`off`, `gemini` or `openai`) replaces the transcription path with a
continuous audio conversation. `runtime/realtime/build.py` builds it from the running service: it
needs the backend's key in the keychain (`GEMINI_API_KEY`, `OPENAI_API_KEY`) and the microphone
permission, and otherwise leaves a warning and returns none. `runner.py` reads microphone chunks,
sends PCM16 and plays what comes back, so the audio of what the person says goes to that provider
while the conversation runs; the pictures it sends go there too. `agent.py` handles the tools of
`data/prompts/realtime.yaml`: `act` (action lines), `find` (a described target to a reference
valid only while the screen is unchanged), `check` (a yes or no about the screen), `say` (text to
the client), `mark` (only `draw`, `note` and `erase` annotation lines) and `task` (delegate,
status, stop). An `act` or `mark` call carries at most the stricter of
`limits.maximum_lines_per_call` (12) and `chain_lines` (24) lines; an oversized call runs no line.
Both batches stop at the first fault: a malformed or unresolved line, a failed action, a line
outside the `mark` whitelist, a stop or a guide-mode change ends the call and later lines do not
run. Every tool call and delegated task runs as an untrusted caller (`runtime/recall/access.py`),
so it cannot add, edit, forget or clear saved facts or taught aliases. `resolver.py` matches
a described label to an element of the accessibility tree (it can also take a pointer model that
reads a picture, but none is connected), `pacing.py` limits how often a picture is sent (at most
once a second, `runtime/realtime/settings.py`), and `bargein.py` cancels the reply, stops playback
and sets the stop flag when the person speaks or says a stop phrase. `gemini.py`
speaks Gemini Live over `runtime/host/gemini_socket.py`; `openai.py` speaks OpenAI Realtime over
`runtime/host/websocket.py`. The Gemini model is named in `data/realtime.yaml` (`gemini-live-1`),
and the OpenAI model ships as `gpt-realtime` in `data/realtimeopenai.yaml`.

The runner keeps polling while a bounded serial worker handles screen tools. A stop in a poll
takes priority over that poll's tool calls. Cancellation invalidates queued work and prevents
late results from being sent. Only the stop revision owned by the interruption may be cleared.

The OpenAI backend groups tool outputs and an eligible image into one continuation. It waits
for the active response to finish and for the tool results before requesting the next response.
Cancellation discards pending continuations. Screen capture and upload limits stay independent.

`task.py` hands a delegated long task to the cloud planner on a worker thread, so the conversation
keeps talking while it runs. One actor at a time: `act` and `mark` are refused as busy while a task
is running, the task's own stop never clears a double Escape, and a finished task reports its state
without the plan's answer text (`runtime/realtime/task.py`, `agent.py`). The `check` tool asks the
routed cloud judge, and a delegated task runs with the command loop's automatic turn allowance
(`runtime/longtask.py: AutomaticTurns`).

`runtime/speak.py` is the policy for speaking a reply: it strips markup, refuses empty, URL-only
and number-only text, cuts to `speech.max_chars`, respects `speech.enabled`, the saved
`speak_replies` and whether the microphone is capturing. `runtime/host/speech.py` is the macOS
`Voice`: it synthesizes a short reply with an installed voice of the language and plays realtime
PCM without blocking. The policy and the host voice are implemented and unit tested; the live
conversation plays through `Voice`, and the saved `speak_replies` choice is read on each reply, so
the ordinary command loop's answers are spoken too (`runtime/announcing.py` watches for a change
and silences a reply in progress). Both realtime backends are implemented and unit tested with
fakes; live verification against the services is pending.

### Guide mode and app notes

`runtime/guide/request.py` recognizes a request opened by one of the `guide.openers` of the
language pack; `policy.py` allows only the verbs that show something (`data/guide.yaml`) and
returns the refusal for any other; `steps.py` numbers the draw lines. `data/prompts/guide.txt`
instructs the planner to answer, point, note, read or wait, never to act. The mode (`act` or
`guide`) is saved under the `agent_mode` key of the settings file and travels over the protocol as
`mode`; the command loop enforces it when a command starts and before every action, including an
action fired from a partial transcript, so with `guide` saved only the showing lines run even while
the words ask for an action (`runtime/guide/`, `preferences.mode()` in the gate, `runtime/live.py:
_guide_reply`). The activation (`hold`, `wake` or `always`) keeps the `mode` key
(`runtime/activation.py`, `runtime/preferences.py`).

`runtime/appnotes/` keeps the person's standing preferences for one app, in the user's own words:
`python -m runtime.appnotes add|list|remove|clear` writes `app-notes.json` under the support
folder, bounded to ten apps, five notes each and 200 characters. `select.for_app` gives the notes
of the app in front to a planner whose `plan` takes notes, under `data/prompts/appnotes.txt`;
they are preferences, never permission to send, delete, pay or install. `spoken.py` recognizes a
whole sentence that states a general preference (words in `data/lang/*.yaml: rules`) and `voice.py`
keeps it for the app in front with no model, before the negation guard and the router see it; the
answer says what was kept and that "forget that rule" takes it back. Only the user's own transcript
can become a rule. A risky order, a secret, guide mode, a dry run and a model or external caller are
refused. A changed rule also drops the learned skills of that app, which would run without it.

### MCP server and self-checks

`runtime/mcp/` serves Airflow over the Model Context Protocol on standard input and output, with
`runtime/mcp/facade.py` holding the tasks and `runtime/mcp/tools.py` the tool table. Without
`--live` every action is checked and not carried out. [MCP.md](MCP.md) describes the tools and the
safety rules.

`runtime/captureprobe.py` proves the window in front can really be captured: it grabs the front
window, samples a coarse grid and rejects an image whose samples are all one color (a blank, black
or flat window), and reports permission, no window, empty image or error. The service starts a
watch while looking is on and warns with the language pack's `warnings.capture`;
`python -m runtime --doctor` runs it once and names the Screen Recording pane. `benchmark/speed/`
runs the real loop, action parser and safety rules against a simulated
planner, app and executor to report the loop's own cost before and after the simulated waits; its
README carries the measured table and its conditions.

### Keyboard and input injection

- `runtime/host/events.py` is the injectable input bridge for Quartz-style keyboard and mouse
  events: `use_keyboard(keyboard, pause)` selects a bridge and clock for tests, and the default
  resolves `Quartz` lazily on first use. It tags Airflow events with a magic user-data field,
  tracks keys, modifiers and mouse buttons the agent still holds, routes events to the session
  tap, hardware tap or target pid, and exposes pointer position, idle time, release and media
  keys (AppKit imported lazily). Every pointer and wheel event is posted with no modifiers: the
  system gives a new event the ones of the last posted combo, which stay set after its release.
- `runtime/keys.py` builds on `events`: parses combos, chooses layout strokes, types in chunks or
  physical key strokes for hardware apps, clicks, glides and drags while checking `should_stop`,
  and releases only inputs it owns. It reads locale settings from Foundation lazily.
- `runtime/layout.py` maps characters to keycodes and modifiers: US keycodes and a non-darwin
  fallback keymap, with an injectable `KeyboardLayout` (`use`) and the macOS Carbon adapter in
  `runtime/host/carbon.py`, which loads Carbon through ctypes only when used on darwin.
  `runtime/scroll.py` injects an events object (`Scroller`), defaulting to lazy Quartz wheel
  events through `runtime/keys.py`. `runtime/pageedge.py` presses Home or End (or turns the wheel in
  bounded steps) and reads the page back before believing a scroll reached its edge.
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

- `runtime/routing.py` recognizes an open-ended activity from the language pack's `activity`
  words (`activity_like`) and routes it as a task with an automatic turn allowance
  (`runtime/live.py`, `runtime/longtask.py: AutomaticTurns`); without a planner it says what the
  activity needs (`activity_message`).
- `runtime/files/` works on files by path, with no window: `rename "path" "new name"`,
  `move_file "path" "folder"`, `copy_file "path" "folder"`, `make_folder "path"`, `trash "path"` and
  `list_folder "path"`. `places.py` takes only whole paths inside the person's folder, after its
  links are followed and whatever the capital letters, and never a hidden one, what the system and
  the apps keep in `~/Library` (iCloud Drive and other cloud folders are the person's), nor the
  trash or the root of a cloud account themselves; a home folder named in the person's language is
  the one on the disk (`spoken.py`). `work.py` does each line through `runtime/host/files.py:
  Files`, never over something that is there and never erasing it, and then reads the disk: a line
  whose result is not there fails. What the system does not let be renamed stays as it was: it is
  copied and taken away only to go to another disk. What a line says goes whole into the history
  (`runtime/resultline.py`): the path it has now and the lines that undo it. A path has no wildcard,
  and a new name keeps the extension of the file unless it ends in a known one (`data/fast.yaml:
  file_endings`). A list ends its reply and comes as a note of the next turn, as the text of a page
  does (`listing.py`). The lines do not ask about the window in front nor wait for it
  (`running.py`). `trash` is classified as a deletion (`runtime/safety.py`). They are not learned as
  skills nor replayed. The planner is told of them only when the app that shows files is in front
  (`data/fast.yaml: file_browser_bundles`), the request says a word for files (`file_words` of the
  language packs) or the task already used one (`telling.py`). The folder a window shows is known by
  the files in it when its title names it (`runtime/openfile.py`); a planner that sees only controls
  is not told the path in front.
- An undo (`key cmd+z`, which "undo that" is) takes back what the last command did with files
  (`undoing.py`), while it is less than 3 minutes old, the app in front is the same one or the one
  that shows files, Airflow typed or pressed nothing since and no later command did anything;
  otherwise it goes to the app in front. A file that cannot go back is left with the steps that
  count on it for another undo, and the others are taken back (`restoring.py`).
- `runtime/routines/` handles "save this as <name>" and "run <name>" by voice: `voice.py` reads the
  phrases from the language pack, records the task that just finished, and replays a saved routine
  step by step against a fresh screen. It ships off (`data/fast.yaml: routines.voice`,
  `voice.is_enabled`), and a replay is fail closed: a step it cannot tie to the recorded place and
  control hands the rest back to the planner (`voice.py: _replay_stepwise`). Saved routines are
  listed in the client's Settings > Routines.
- `runtime/world/` is what Airflow learns about the apps it uses. `course.py` follows one request:
  it keeps the steps that ran, offers the learned skills to the planner as notes and runs the ones it
  names; `hooks.py` ties it to `runtime/session.py`. After a task that ended well, `learn.py` turns
  the steps in each app into a skill, with the values the user said as parameters, and keeps the
  request when it can be solved again without a planner (`requests.py` drops one that ran and was not
  enough); a task that failed by itself leaves what its steps brought up and, as skills on trial, the
  steps that were seen to work, which only the planner can run until a task ends well with them
  (`Skill.is_proven`);
  `repair.py` mends a skill whose replay stopped by its own fault: its steps from there on
  become the ones the planner finished with, when they use the same values and either bring up what
  the skill is known by or were all that the request asked for; `detours.py` leaves out the ways
  round and `privacy.py` what must not be written. `name.py` asks the planner in use for a
  readable name in the background. `match.py` finds the skills for a request, or for the first part of a
  longer one that `prefix.py` can tell from the rest, and `perform.py` runs
  them: each step waits for its control on a fresh read (`controls.py`, by kind and label), stops at
  the first difference and hands the rest back to the planner. A row, a cell, a link or a tab that is
  missing from a whole and still screen is looked for once by turning a few pages (`seek.py`): a list
  moves by the accessibility action of its scroll area (`runtime/scrollarea.py`), and a page by the
  executor's own scroll, because browsers offer no such action. The state of a switch or a checkbox is
  part of what a skill expects, so one that is already on is not pressed again. A line of the planner for one that
  was not on its screen goes back to it when the control comes up already on: pressing it would turn it off. A local planner first chooses among
  the skills alone, without reading the screen, because its prompt is the slow part. `store.py` and
  `codec.py` keep `world.yaml`; `share.py`, `impersonal.py` and `exchange.py` give the part that is not
  about anyone to another person and add what another person gives. `shipped.py` reads the skills of
  `data/world/` that can run in the interface language, and `layers.py` puts them under the person's file:
  one that a task uses moves to that file and is listed there as taken. "Learn this app" (`voice.py`, `explore.py`) visits the tabs of the
  app in front, the rows of its sidebar and the tabs inside each, records what each tab shows and opens
  again what was open; nothing explores on its own. `navigation.py` says which places can be visited:
  a sidebar only when it divides the app, never next to a list or a text, where its rows are the
  user's. The note for the planner puts the tab that leads to another before it. `commands.py` keeps
  the menu items that have a shortcut, from the same accessibility read as any other, which opens no
  menu; the planner gets the few that match a request that names an app not in front. "That was wrong"
  (`forget.py`, from `runtime/livememory.py: _forget_last`) takes back what the last command taught,
  also when its learning is not written yet, and drops the request that ran for it; a skill that was
  known before gets a loss instead. `again "old" "new"` does the last item of the same task once more
  with other values (`again.py`): the item begins at the first step that uses a value or, when the
  screen is not ready for that one, at the closest step before it that brought something up, so the way
  there is not repeated. It runs like a skill, also with learning off and in a delegated live task, and
  what is learned from such a task is the single item. An item with a risk, one that crosses apps or one
  whose beginning is not clear goes back to the planner.
- `runtime/loops.py` and `runtime/progress/` guard repeated steps: a line run three times in the
  last ten steps on the same screen is a loop, and a command shortcut (with Cmd/Ctrl) repeated
  three times on a changing screen is warned once and stops after three more repeats. Scrolling and
  unmodified keys are exempt; an explicitly requested key repeat is allowed up to its named count
  and stops on the next, and a named repeating goal keeps its own completion check. Progress
  replaces clock readings that include seconds with a placeholder before comparing screens
  (stateful and editable values keep theirs), so ticking clocks do not hide a no-effect loop, and
  renumbered ids, advancing counters and forward scrolling are not stagnation
  (`runtime/progress/stagnation.py`). A rescue round that changed the screen, or that went on
  watch, hands the task back with only the loop error cleared (`runtime/escalation.py`).
- `runtime/progress/roundtrip.py` notices a task that goes in circles on screens where something moves
  by itself. `places.py` reads a screen as its words, with every figure and every text that holds one kept
  apart, so an age or a countdown, or a read that misses it while it is redrawn, does not make it another place. The same steps three times over on the same places are a
  circle when most of the rounds moved no figure: one that the steps move (a score, a quantity, a page
  number) changes in each of them. A figure seen to move while nothing was done, after two different
  steps or in a second read in a row, is left out, and so are the pixels of a control that names one.
  A circle never ends the task. The planner is told the steps it repeats and the places it has opened,
  is told after the command to do none of those steps, and thinks, until it opens a new place or another
  step does something. The rescue takes over for as
  long as it opens new places, then hands the task back. An exact repeated cycle still stops a task,
  unless it waited between the rounds. One press or click alone is not such a round: when it ran twice in a row and
  changed nothing, with a wait after each, the third is kept back and the planner told (`runtime/progress/misses.py`:
  `hold_back`), and insisting ends the task as stuck. A number of times that the person gave ("five times") is carried
  out first, and a request with no end ("keep pressing", "until it says ready") or a task on watch is never held back
  (`runtime/progress/repetitions.py`, with the words of `repetitions` in the language pack).
- `runtime/progress/unfilled.py` notices a small window with an empty field that a task opened and left twice
  for the same unchanged screen, with nothing written in it. While it is in front again, the planner is told to fill
  it in or to leave it.
- `runtime/progress/atlas.py` keeps the last places of a task, only on this Mac. When most of its last changes of
  place brought back one already read, with no figure moved and nothing written meanwhile, the planner is told once
  for each step what those places said about the request (`telling.py`) and which links and rows close to it were
  never opened (`leads.py`): the ones in front, or else those of other places and the parts of what is open. A
  control with a risk is never one of them, and a planner that sees no content is told only names of controls.
- `runtime/progress/returns.py` notices a step that brings back a part of an app the task has seen, by the same
  control or with the same words. A planner is only shown the screen in front, so the text of that part is then read as
  its own `read` line does (0.2 s) and goes with its notes as what was last seen there, for the last three of them and
  4,000 characters each (`runtime/notebook/`): it no longer goes back and forth to see again what it saw. A planner that
  sees only controls gets none of it.
- `runtime/progress/refusals.py` remembers what was chosen when a step only added a text that refuses it for what it
  is (`refusals` in `data/lang/*.yaml`). After the second one the planner is told what was refused, to choose another
  one in front, and which parts of what is open it never opened, until it opens one or another choice passes. A text
  it wrote, such as a name already taken, is no such choice.
- `runtime/contextanswer.py` answers visible-text, controls and screen-summary requests from one
  fresh snapshot with bounded, deduplicated text. It fails closed on
  sensitive content or protected controls, terminal screens (by bundle, title, name or embedded
  terminal element), field values, scoped sheets, dialogs and context menus, and failed or partial
  reads; `runtime/orientation.py` answers foreground app and window questions from verified
  metadata.
- `runtime/settingslive.py` applies a client settings change to the running service: idle release
  and language take effect at once, and a change to conversation, activation, hold key or language
  restarts the listener (`runtime/service.py: restart`); a cloud or account change invalidates the
  connection, so the judge that decides whether always-listening speech was addressed is re-resolved
  (`runtime/addressing.py: ConnectedJudge`). `runtime/wiresettings.py` carries the settings the
  client saves, including `judge`, `judge_model`, `look_strict`, `idle_release`, `metrics`,
  `most_usd` and `shipped_skills`, so they are no longer data-file-only.
- `runtime/statusflags.py` rides `checking` (a judge request for the current task is in flight) and
  `guiding` (the command runs under guide behaviour) on the `state` message (`runtime/server.py`).
- `runtime/usage_log.py` writes `logs/usage.jsonl` only while recording is on (the saved `metrics`
  choice and the metrics store's own switch) and clears it with its rotations. `runtime/callrecord.py`
  builds the per-call row it writes (provider, model, route, tier, timings, tokens, cost, elements
  sent and dropped, whether the picture was left out and whether the reply was cut), with no words
  the person said or saw.
- `runtime/recent.py` keeps the last requests in the same window in memory, bounded to four
  exchanges for three minutes, and gives them as a note only to a follow-up whose words the rules
  do not resolve (`data/prompts/recent.txt`); a changed place clears them.
- `runtime/valuecontrol.py` sets a slider, a stepper or a date control through accessibility when a `type`
  line gives it a number in its range or a date (`runtime/moments.py`), and reads it back;
  `runtime/linebreaks.py` refuses a text with line breaks or tabs where Enter is classified as a risk.
- `runtime/pointfresh.py` keeps a point line planned on a picture across a re-read when the pictured
  region around its points did not change.
- `runtime/savepanel.py` saves the document in front through the app's own save-as panel: it goes to
  the folder with `cmd+shift+g`, sets the name, reads both back, answers the replace prompt for a
  file the request named and the question about its extension (`runtime/saveprompts.py`), and confirms
  the write. The file store is `runtime/savefiles.py`, the menu
  entry is `runtime/savemenu.py`, the path must be inside the user's home folder, and a save over an
  existing file is classified as an overwrite in `runtime/safety.py`.
- `runtime/aboutsearch.py` builds a known site's own search address for a topic named with an about
  phrase ("the article about X on Wikipedia"), reusing the playback query rules.
- `runtime/repeated.py` does a `key` or `scroll` line as many times as it says (`key down x5`). Its risk is judged once,
  before the first; the stop, the app and window in front, the focus and the clipboard are checked again before each. The
  first that is stopped or does not go ends the rest, and the result tells how many ran: it has failed, and is never
  stale, once some were sent, so no caller sends the line again from the start.
- `runtime/world/submenu.py` looks for a menu item named by a line that the open menu does not have: it opens the one item
  that leads to another menu and shares most words with the name, and presses the only new item with all of them.
- `runtime/menus.py` finds and notes the menu a secondary click opens, so the next read lists its
  items, trying the element, its holder and the app.
- `runtime/snapshot.py` defines the portable `Snapshot` and `Element` schema, `quote_field` and the
  escaped text and controls-only forms; `runtime/axtree.py` re-exports them and owns the Mac-only AX read.
- `runtime/site_catalog.py` and `runtime/site_urls.py` own site data and URL building: the
  catalogue loads `data/fast.yaml` and `data/sites.yaml` once into folded site names, search and
  player tables, browser apps, host-to-site map and search roots;
  `site_urls` derives site search, people, handle, sort, fact and player key helpers from those
  tables. `runtime/fast.py` re-exports both.
- `runtime/searchgrammar.py` is pure: it takes a language `_Pack`, folded and raw tokens and
  `SearchRoots`, and returns match lengths, intents, site mentions, sort order and split decisions.
- `runtime/commandwords.py` knows the everyday commands ("cerrame la pestaña", "turn it up a bit"): what each one
  does is in `data/fast.yaml: commands`, the words that ask for it are patterns in the `commands` block of a language
  pack (`runtime/spokenpattern.py`), and only a whole request counts. One marked `early` runs while the person speaks,
  once the next step begins or after a short pause; every other one waits for the end of the sentence.
  `runtime/appswitch.py` goes to an app or a site, or quits an app, only by its exact name; `runtime/dictation.py` and
  `runtime/writtenhere.py` write what is dictated when a text has the keyboard; `runtime/namedcontrol.py` presses the
  only control whose name was said; `runtime/ownlink.py` prefers a link of the page to a site or a folder of its name.
  What none of them is sure of goes on to a model.
- `runtime/ownsearch.py` tells a search inside the person's own mail, notes, chats or files ("search in my mail
  for the invoice") from a web search, with the closed lists of `own_places` in each language pack; the
  planner takes it. A searchable site that is named or open wins.
- `runtime/orders.py` tells an order that follows a search ("book it", "buy two tickets", "reservalo") from more words to
  search for by its shape, with the lists of `search_orders` in the language pack: a verb joined to its pronoun, any word
  before a pronoun, or a verb and the word that opens its object. `searchgrammar.is_order` adds the fixed phrases of
  `search_breaks`. After words that say what something is for (`purposes`: "apps to", "requisitos para") the shape tells
  nothing, since the search has verbs of its own ("apps to record and share my screen"): only those phrases, an ordinal or
  an opening verb end it. What is dictated is never cut at an order.
- `runtime/visible.py` reads a request to play what is in front (`Target.MEDIA`): `shown`, `from_start` and `again` of
  `data/visible.yaml` hold its words. `runtime/livegrounding.py` answers it with the page's own key, the only play button
  or, when there is a planner, a turn of it that may not open an address; going back to the start is never taken for the
  play button while a planner can be asked.
- `runtime/frontsearch.py` leaves to the planner a search that names no web, engine or site (`Step.is_unplaced`,
  set in `runtime/fast.py`) when the app in front is not a browser and its window shows a search field. It holds from
  the first partial transcript. With no planner, in a browser or with no search field, the results page opens at once.
  A browser that `browser_bundles` does not list is told by the field it has outside its page.
- `runtime/reconcile.py` is pure: it compares final `Step` entries with `FiredClauses` (fired line,
  words, whether the brain acted) and returns misfires plus `released_clause` or `should_halt`.
- `runtime/wiretypes.py` holds frozen protocol records, allowed values and `MAX_RECORD_BYTES`;
  `runtime/wire.py` validates and encodes JSON lines per `protocol/airflow-protocol.v1.json`.
- `runtime/privatelog.py` appends a JSON payload as one JSONL row per path under owner-only modes
  and rotation (`LOG_MAX_BYTES`, `LOG_BACKUPS`), rejecting unsafe paths, links and owners.
- `runtime/failuretrace.py` keeps what broke and was got over in `failures.jsonl` of the same folder: when, what was being
  done, the kind of the error and the lines of Airflow's own code it came through. Its message may quote the screen and is
  never kept. `python -m runtime --doctor` tells the last one.

## When something on this Mac breaks

A fault costs the smallest part it can, is written down and the task goes on:

- A line: whatever breaks around an action fails that action alone (`runtime/attempt.py`), and the planner reads that part of
  it may have happened.
- What this Mac does by itself in a window that moves (`runtime/sturdy.py`): a line that steers, places, aims or hits and breaks
  is told once, that kind of line is not taken or offered again in the task, and the planner is told to plan the keys itself.
  What breaks on the thread that goes on between two lines counts the same. A wait that breaks runs nothing under it, and a
  window that cannot be followed is an ordinary one.
- A reply whose lines cannot be read ends there (`runtime/mishaps.py`), and the planner is asked again. Three in a row with no
  line in between are a fault of the turn.
- A turn (`runtime/goingon.py`): the request goes on once, on a fresh read, with all that was done and told in its history. A
  line whose fault came right after it ran is told as done with nothing seen of it. Both parts are one report, closed and
  written once: what was done, the answer that was told and what was spent stay, so the end is checked against all of it and
  the cost and time limits go on from where they were, as do the waits that a task for somebody else was allowed. What was read
  or written down for later (`remember "..."`) is told again. What ran last is given the time of one wait to show before that
  read, so the planner does not send it twice. Only the turns are counted anew. A second fault ends it with a sentence for the
  person, and a fault after its end changes nothing.
- A command (`runtime/lastword.py`): it is let go of, the person is told and the next one runs. One that was stopped is let go
  of with nothing told.

A stop is a stop in all of them, and what the planner's service fails at is not a fault of this Mac: it keeps its own message.

## Cloud consent, history and local secrets

Cloud planning is opt-in and off by default (`runtime/cloud.py`,
`runtime/intelligence/connection.py`). `AIRFLOW_CLOUD` decides first (`1`, `true`, `yes`, `on`,
`auto` enable; `0`, `false`, `no`, `off` disable), then the saved `"cloud"` choice, then naming an
account (except `none` and unknown values). An explicit `"cloud": false` keeps planning local even
with a named account or a stored key. The account is `auto` (the first available of a stored key,
`claude` and `chatgpt`), any vendor of `data/providers.yaml` (`key`, `gemini`, `groq`, `ollama`,
and so on), a vendor with its model (`groq:some-model`), `claude`, `chatgpt` or `none`. The
terminal `auto` account needs `OPENROUTER_API_KEY` in Airflow's keychain entry, the Mac app
requires an explicit account choice.

Without the trained selector the same cascade starts one step shorter: `action/ruled.py` stands in
its place and decides nothing, so what the rules leave goes to the chosen account, or ends with the
language pack's `warnings.needs_a_model` when there is none (`runtime/unaided.py`). A speech model
that cannot be downloaded leaves typed commands working (`runtime/speechmodel.py`), and
`python -m runtime --doctor` (`runtime/doctor.py`) says what is present and the next step.

For multi-step requests routed as tasks, `runtime/live.py` passes an automatic turn allowance
to the session. With `long_task.continue_on_progress` enabled, a verified new effect after an
action renews the turn, picture, default action and time allowances for automatic and long tasks.
The cost limit covers the whole request: US$10 as shipped (`long_task.most_usd`), or the saved
`most_usd` choice, read when the request starts, where 0 means no limit. Without renewal, a new
effect at the initial boundary can earn one more decision.
An explicit numeric limit takes precedence over the planner's `long` directive. A task the
planner calls open-ended (`long`) that is waiting for the other side (a game, a page that loads
on its own) waits locally while the screen is unchanged instead of asking the planner, backing
off up to `long_task.wait_ceiling_s` (`runtime/longtask.py: can_recheck`, `recheck_wait`). A
`wait` in the reply that acted is short, because the answer may already be on the screen. Every
other task, automatic turns included, gives a wait the short fixed `long_task.wait_s` and may
spend at most `long_task.wait_budget_s` in waits that saw no change before it ends with "nothing
changed while waiting"; a wait that sees the screen change resets that debt. A `wait` right after an
action whose effect was already seen is one slice (0.25 s) that checks the screen holds still, unless
somebody else may answer: an open-ended task, a request that names a game or activity, or one whose
planner had to wait again twice (`runtime/turnwaits.py: awaits_others`).

A request may depend on something that has not happened yet ("if she declines, page the backup",
"avisame cuando termine la descarga"). The planner decides that, not the words: it replies
`wait "what it waits for"`, and that line puts the task on watch (`runtime/onwatch.py`). It knows the
line from one paragraph after the command, added only when the words hold a condition or a time
(`runtime/awaited.py`, `data/lang/*.yaml: awaited`); a question with those words is still answered at
once, and in a request without them a wait that names something is a plain wait. A request with a condition that the rules leave open is planned whole, because neither the
selector nor a learned step can check the condition. While the task is on watch:

- The screen is read locally every 0.25 s (`runtime/otherside.py`). A change of words or controls goes
  to the planner at once, one of figures or pixels alone every `long_task.watch_figures_s`, and a
  screen that stays the same every `long_task.wait_ceiling_s`, or every `long_task.watch_clock_s` when
  an hour was named, because the time of day that ticks counts as no change.
- What came and went is kept with its second, twelve texts at most (`runtime/sightings.py`), and told
  to the planner as a note, unless it sees only the names of controls. A text that only went for a moment
  is no news. One that did so before and comes and goes again only flickers, as a read of a busy page misses some texts:
  the model of the task looks at four such turns in a row and the fast one at the rest, until something new shows, the
  task acts, it is told again what to do in the wait or 30 seconds pass with no look. A page that flickers all the time
  so gets about four looks every half minute. What went is dropped before what appeared. Under it go the last values of the named
  figures that changed (`runtime/figures.py`), so a price that rose between two turns is told, and the
  seconds to the hour that the request names, by a clock that the screen itself shows
  (`runtime/deadline.py`). Nothing is read during the planner's own reply.
- After the command it is told now and then, every 30 seconds at most, what to do in the wait
  (`runtime/watchadvice.py`): to open and fill in what it will need, until it did something on watch, and
  to look in another place or load the page again once no new text has shown for 30 seconds.
- A `done` or an answer right after the planner's own wait gets one reminder that it is on watch. What
  the planner says next stands, so it ends the task as always.
- Waits do not add up to the limits that end a task, and a line that the moving screen dropped counts only once
  30 of them passed with none that ran. The time and cost limits, a stop and a closed window do end it.
- Nothing is learned from the task: its steps alone would run before the thing happens.

A planner may write down what a later step needs with `remember "..."` (`runtime/jottings.py`): the line does nothing on
the Mac, and the last 12 come back with the notes of every later turn of the task.

When one action answers what is awaited, the planner prepares it (`runtime/wordwait/`): the lines under
`wait words "parcel" "delivered"` run once one text of the window, or the name of a control, that was not on the screen the
reply was planned on has all those words (`words.py`: case, accents, simple endings from `data/lang/*.yaml:
awaited.endings`, and never a text that denies them). `wait gone "loading"` waits until no text has them, twice in a row,
and `wait enabled "Continue"` until a control with that name can be used. While it holds (`trap.py`):

- The window is read as the watch does, with no menus and no picture, every 0.15 s, or half of the time when a read takes
  longer. Texts are compared in full, also past the 80 characters and the 60 texts that a planner is shown.
- The read that shows the words is the one the lines run on, with every check. A control that the page drew again is tied to
  the one of its kind and name when that name tells it apart (`runtime/redrawn.py: tied_by_name`).
- Any other new text or control opens a turn, on the read after it, as its words may still be arriving. So do texts that
  stay away for a second, and another window or page. Figures that tick and pixels alone wait for
  `long_task.wait_ceiling_s`, which ends the wait. A stop ends it at once.
- Words that are there already run nothing: a turn opens at once and says so. The same words asked again wait for a new
  text that has them.
- The history says what came, or why the wait ended with its lines as not run. A reply with only `wait` then sets the same
  wait up again with its lines (`hold.py`), which a quiet turn of the fast model does too.

Words drawn in the pixels alone are not seen, nor is a sentence that a page splits over several texts.

A live conversation hands what has to be done then to the same loop with its `task` tool. That tool returns
no answer text, so a request only to be told of something is not handed over.

The stop flag remains active throughout. A repeated action cycle or missing field readback
can stop the task even when turns remain. A cloud task never ends without a reason
(`runtime/taskends.py`, `runtime/session.py`, `runtime/closing.py`): a chained line the
destination check dropped and a reply that ends without `done` get another round, a reply with no
action line is told to the planner once, a run of `idle_rounds` rounds with no action ends the
request (a continuing task gets one fresh planning window after a stale target), and a line that fails or goes stale three times in a row counts as repetition. A task
that ended without an answer is closed by one planner `answer` line saying what was done and what
was not, with the language pack's unfinished wording as the fallback
(`runtime/closing.py: close_report`). An answer whose own `done` was sent back is
dropped when a later reply did more and the task ended well, unless the request asked to be told
(`runtime/asking.py`). One from before the last step is kept, and the closing words of a long task
take its place when the planner gives them.
Planner turns with notes also get a bounded summary after two action receipts. It names
the verbs and outcomes without arguments, paths or ids. A long task near its turn limit also
gets a closing hint. Neither hint can authorize an action or prove completion. A task the
planner left undone is never handed to the local selector (`runtime/live.py`).

A turn is asked to think only when it has something to work out (`runtime/afterthought.py`): its last
step came to nothing (no effect, a rejected input, a result that is not visible, a stale target, a
repeated cycle, a `done` that was sent back), its picture carries the click trail described below, it
looks at what it just wrote (with no thought a model writes the same again instead of ending), or an
open menu asks for one of its choices, which may write the same value in another way (16:30, 4:30 p.m.).
That one turn asks OpenRouter for low reasoning effort (`runtime/intelligence/dispatch.py`). An activity,
a recovery round and the advanced option ask for it whatever the last step did, except where the window moves by
itself: it goes on during the thought, so there only a step that came to nothing asks for it; see
[INTELLIGENCE.md](INTELLIGENCE.md#route-by-kind-and-account).

Three or more clicks in a row at about one place of a drawing that only switch between two screens
are told as such, with what to do next, on that turn alone (`runtime/progress/cycles.py: PlaceClicks`).
That turn also thinks. It never stops the task: the stop for an exact repeated cycle is separate.

The lines of one reply run in order until one fails, is refused, goes stale or the reply ends, up to
`data/fast.yaml: chain_lines`. One rule decides whether a later line may run after the screen
changed (`runtime/chain.py: follows`): a line that names no element id runs while the app in front is
the one the last line was aimed at (the app or the page it opened), and a line that names an element
id runs while that id still names the same element in a fresh read (`is_same_element`, or
`revive_point_line` for a point line). A reply with more lines than the limit stops there and is
planned again with the lines that ran.

`runtime/snapshot.py` defines the visible part of a screen for both full prompts and deltas.
`runtime/treediff.py` pairs duplicate labels by the item they are in, then by occurrence (the per-task conversation is
`runtime/conversation.py`, shipped off); the conversation resets when page evidence is withdrawn,
drops its previous screen when the screen is withheld, and tracks notes by content. Execution separately checks identity,
including handles and changed control states. A coordinate action needs fresh planning after
a screen revision.

Controls that share a kind and a name (without the internal id a page may add after a dash) are told
apart by `runtime/items/`: each gets in `Element.item` the words of the row, card or message it is
in, listed as `button "Delete" in "Ana Lopez | see you there"`. They come from the largest container
of the tree that holds only that control and is still one item, else from the texts drawn in the same
line, else from the texts written before it; what every item says is left out. An item takes 60
characters, fewer in a long list and out of view, and a text it says whole is not repeated in the
`text:` line. A control of a page with no name, in view and at the size of a control, is listed by its
place (12 at most). `Element.label` keeps the name as the app wrote it, and neither the plain form nor
a planner in `cloud_sees: controls` is told an item or a control without a name.

On a large screen (more than 60 eligible window elements, menu items and texts, or a projection
limit exceeded), `runtime/relevance/` narrows window elements, menu items and visible texts to the
command. Open-menu items come first, protected controls (focused, selected or editable) and
focused, selected or marked menu items are kept, remaining non-secure lines are ranked by folded
command-word overlap (exact words or a common prefix of at least four characters), duplicate
element labels are capped at two (a control in view of an item of its own is no duplicate), repeated static text lines are removed, and unfilled slots take
the earliest lines in original screen order. Negative projection limits remain unlimited. The same
selection feeds full prompts, tree diffs and rolling conversation deltas; a diff is sent only when
shorter than half the selected full screen, and controls projections still withhold
content. With a page open, or in a browser with none, only menu items with a shortcut are sent
(`runtime/snapshot.py: Projection`), plus those the command names
(`runtime/relevance/tokens.py: is_named`), which also stay listed once `runtime/briefing.py` leaves
the menu bar out; coming back to an app from another one or from a page lists it again. In a browser it leaves out the menus
and the buttons and fields of its bar after the first two turns with a page in the whole request, since the planner has lines
of its own to go to an address, back or to a tab. The button that loads the page again (`data/lang/*.yaml:
fast.reload_controls`), a control that was not there at first, one with the keyboard and the open tabs stay, and everything is listed after a step that came to nothing, with a dialog or menu open, or on a turn that is told
what to do in a wait. Sent and dropped element counts use the selected view.

In `cloud_sees: content` (the default), a request carries the transcript, app and
address, window title, elements, visible text, non-secret field values and prior action lines with
their outcomes and a bounded detail of what each did (a successful `copy` carries the first words of
what it took, cut and masked like a failure's); on long tasks above 80 lines, history is
bounded to the first 6 and last 74 lines with a marker for omitted actions. In
`cloud_sees: controls`, the element list is reduced to ids, kinds, flags, safe control labels and
menu items with a shortcut, `read` returns no page text and no picture is sent; prior action
history is reduced by `runtime/historyprivacy.py` to action verbs with element ids (both ids for a
drag) and exact runtime hints, dropping arguments, outcomes, drag effects and malformed or
unrecognized lines, so a copy is reported only as `copy`.

Spoken passwords are masked to `{secret.N}` before any rule, model, report or log sees them
(`runtime/me.py`, `runtime/live.py`, `runtime/service.py`) and are typed only into password fields. Values from `me.yaml` of four or more characters and spoken passwords
are replaced with placeholders before a cloud request leaves. With `look.strict` on, credential
controls, card-like numbers and sensitive phrases block screen capture for looking, including text
visible only in the pixels; with it off (the shipped setting) they do not. In `content` mode,
ordinary window text is not filtered for card-like numbers or sensitive phrases.

## Looking at the screen: one picture per turn

Looking is on by default (`data/fast.yaml: look.enabled`) and a picture is taken on every turn
(`look.always`); a saved choice in the app wins for whether looking is on, the every-turn picture
also requires that consent (`runtime/picturebudget.py: is_enabled`, `always`), and `AIRFLOW_LOOK`
decides it for one run (`runtime/look.py`, `runtime/preferences.py`). With `cloud_sees: content`,
every turn of a cloud planner whose `plan` accepts a picture carries one picture of the window in
front: any vendor of `data/providers.yaml` whose model reads images, and the native Anthropic
brain. A connected planner on a server of this Mac can be given it too when its model reads one, and
that picture does not leave the Mac. Subscription programs (`claude`, `chatgpt`), a dry run and
`cloud_sees: controls` never receive one. The allowance is one picture per turn, shared with sight
drafts; it is at least `long_task.pictures` (16) and grows with a long task's turns
(`runtime/longtask.py`). A picture is prepared while the person is still speaking, on its own
thread, when the app is watched; with `draft.first_turn` it also goes with a first turn asked before
the sentence ends (`runtime/speakahead.py`); it is reused while the app reports no change and otherwise taken
in the turn that needs it (`runtime/live.py`, `runtime/session.py`). An action on a page, a `wait`
and a `look` always get a new one, because a page draws without its browser reporting it. The live conversation follows
its own saved `look_always` choice and the frame policy for the pictures it sends while it runs
(`runtime/realtime/pictures.py`, `runtime/frames/`).

This is what leaves the Mac now, by the owner's decision for this phase. With
`look.strict: false`, the capture gate does not refuse a read with sensitive
content (credential-labelled controls, card-like numbers, sensitive phrases) or pixels that read
as sensitive, and the pixel text check is skipped. A picture of the window in front, including
text visible only in its pixels, can leave the Mac: the live
conversation pictures whatever window is in front as it changes, and any caller of the capture
gate gets the same (`airflow_observe` with `include_picture` pictures one for its client). Setting
`look.strict: true` restores every one of those gates. A window whose read was cut short is still pictured unless `look.strict`
is on, because a large page is exactly where the element list falls short. In both modes the capture
is bound to the exact process, window and document and checked again before it is sent; a changed
foreground app, window or document rejects it, consent is checked again, and revoking consent blocks
capture and sending (`runtime/look.py`, `runtime/picturebudget.py`, `runtime/picturescreen.py`).

The picture shows the page's drawing surface or the whole window, one pixel per point, with red
rulers on the top and left edges that count points from the top-left corner and a faint line every
50 points. The planner acts on a point with `press #N x y`, `open #N x y`, `menu #N x y` or
`drag #N x1 y1 x2 y2` (`runtime/look.py`, `runtime/executor.py`). A point is counted from the
top-left corner of the picture the planner was shown, whatever element #N names, and the executor
converts it to the screen with that picture's frame (`runtime/executor.py: point_origin`,
`runtime/surface.py: pictured_frame`); with no picture the point is counted from the element's own
corner. Unless overridden, a picture
turn uses the planner's own model: an active escalation does not apply to it, and on OpenRouter
`AIRFLOW_LOOK_MODEL` or `look.model` (or an authorized visual route) can choose another model
(`runtime/look.py`, `runtime/planner.py`). A vendor marked `vision: unknown` is sent the picture
once, and if it rejects it the model is remembered as text only for the session
(`runtime/model_options.py`). The tier travels with the request, so a picture turn keeps the model its
request was planned on (`runtime/intelligence/routing.py`).

The pictures of a request keep a click trail (`runtime/clicktrail.py`): a small piece of what each point
the planner clicked showed after the click. Once a click goes back to one of those places, or hides what
an earlier click of the same reply uncovered, the planner's copy of the picture carries under the window
the pieces that are no longer on the screen, each with its `x y`. A button, cell, image, link or row pressed
by its name leaves a piece too, when it showed something new and then looks as it did before the press. A reply
leaves none when controls came up away from the places it clicked, as those of a panel, a menu or another view
(`runtime/opened.py`): only a place that shows something itself was uncovered. For the same reason the pieces are
kept but not sent while a page or a panel is in front that is not the one they were clicked on. At most 32 are kept, and one is dropped
when the window or the document is another one, or the window moved or changed size. The picture kept
on this Mac is not changed (`runtime/look.py: PictureRequest.for_planner`).

The picture has one pixel a point, so on a Retina screen half of the detail in each direction is
gone. The planner asks for a part of it larger with `look #N x1 y1 x2 y2`, `look #N x y` for what is
around a point or `look #N` for an element (`runtime/closer/`). The next picture has that part under
the window, cut from the same capture after the same checks, up to four times larger and never wider
than the picture; it is sent once, and not at all when the window is another one or the part shows
no more when it is larger (`region.py`, `piece.py`). Its red numbers count the points of the window,
so a place read there is acted on as any other. A place given by where it is on the image instead,
below the window, is taken as the one it shows (`points.py`). The planner is told of the line only
on the turn after a click on a point that changed nothing, never in an open-ended activity nor while
the window moves by itself (`telling.py`).

A window may move by itself: a video, a live map, a simulation, a game (`runtime/moving/`). While the planner
answers and nothing is done in the window, its small views are compared (`drift.py`): what goes on changing
from place to place moves by itself, and a caret, a spinner, an animation that ends or the clocks of a page, even right
after the page was drawn, do not (`tracks.py`). The
answer is taken again on every turn. There, a bare key and a click on what is only drawn go out at once or at the
time the reply gives them (`rules.py`, `dispatch.py`): only the stop and the identity of the window are checked,
and nothing waits for the window to be still. A line with a risk, a named control or a text field in its way keeps
every check, as does any line under a dialog or with the strict guards on. The next picture is taken right away, on the
read of the turn before at most once in a row (four times while something is steered), and a timed line is never said to have changed nothing nor learned
as a step. The planner's copy of the picture then says that what it shows moves, how long a reply has taken in this
task, and has under it one or two smaller pictures of the same window about 0.5 and 1 s before (`earlier.py`,
`telling.py`), and the request asks for one short timed series. Any other window is told and worked as before.

What moves is also measured (`reel.py`, `blobs.py`, `path.py`, `measure.py`). The small views of the last 3 s, those
taken between two turns included (`between.py`), are compared with what is behind most of the time, and each thing of the
last one is followed back while it is surely the same. The note of the picture then says in words (`words.py`) how large
it is, which way and how fast it goes, and where its front is when the first line of the reply runs, for at most three
things. Nothing is said of what flickers, stops, circles or ticks, nor of a page that scrolls or of a turn just made.
The planner is asked where to take what moves, in one line that steers, also when it could not be measured; for a
thing that was seen to go in steps, a short timed series as before. A line of a reply that begins with `#` runs nothing.

`wait 0.8` holds the next line of a reply for 0.8 s, counted from the line before it, or from the picture when it
comes first, or from the moment the words of a `wait words` came (`runtime/moving/pace.py`). One wait takes up to 10 s and those of a reply up to 20 s together; a longer
one ends the reply. A plain `wait` still waits for a change.

`wait #N x y` holds the next line until what is drawn at a point of the picture changes, in a quiet window too
(`placewait.py`, `trap.py`). Everything the line needs is checked before, so a bare key or a click on what is drawn goes
out right after the look that shows the change, with no planner turn in between; a line that names a control is checked
again on the changed screen first, and a click on the very place that changed lands on what came there when a fresh read
shows it uncovered and without a risk (`runtime/perception/repaint.py: on_what_came`). Only a few points around the place are captured (`Pixels.grab_window` with a part),
about as often as the capture allows, and compared in color on this Mac with how the place was once it was still
(`change.py`): a caret and what the compression leaves are no change, and what is there already has to leave first. With
what goes there known, the place is looked at a little before or after the point, for the line to land with it there. What
the watch saw since the picture counts (`already.py`): a change that already came sends the line at once, and what has
gone by ends the wait. The wait lasts up to 8 s where the window moves, 6 s where it is quiet and 16 s there for a task on watch
(`limits.py: PlaceLimits`), and ends at once with a stop or another window (`identity.py`). When nothing comes the reply
ends, its next line is not sent and the planner is told why. In a request that holds a condition it puts the task on
watch, as `wait "what"` does (`runtime/onwatch.py`).
In a quiet window one with no step under it is a `wait` for
anything new on the screen, which may show in another part of it (`runtime/moving/placeless.py`).

`steer #N x y` takes what goes along by itself and turns with the arrow keys to a point of the picture, or to several in
their order: `steer #N x y x y` (`runtime/steering/`). Everything it needs from moment to moment is decided on this Mac, so
nothing of it depends on how long a model takes. Every 30 to 60 ms the window is captured at half a pixel a point
(`eyes.py`), and nothing of those looks leaves the Mac. What is drawn anew, look after look, tells what moves, which way
and over which ground (`finder.py`); from there on its front, its way and its speed are followed (`track.py`). All that
is not of the color of the ground is in its way: walls, the frame of its area, its own body (`field.py`). The thing
drawn at the point, found also when the point was read some points aside, is the goal (`goals.py`). The way there is the
shortest with the fewest turns, with room between two turns, some distance to what stands around and a free way past the
goal (`route.py`), and it is searched again on every look. A key is sent as long before a turn as one was measured to take
here, and the next one only after its turn was seen or did not come (`helm.py`). It never sends the key that goes back.
Of several things that move, the one that turns when a key is sent is the one that is steered.

A leg ends when the thing at the point is gone or the front is at the point, when nothing moves any more, when no way is
free for 3 s, when 4 keys turned nothing or after 20 s, and at once with a stop, with the person taking over or with
another window or page. The planner is told how many points were reached, why not the others and where the front was
(`words.py`). After the last point, and until the next line comes or the request ends, the mover is only kept off what is
ahead of it, for at most 6 s, on a thread that looks at the same stops (`keeper.py`). In an open-ended activity that is
done too after an arrow key the planner sent itself, only for what is seen to go the way of that key. Which window is in
front is asked on a thread of its own (`guard.py`), as an app that draws all the time may take longer to answer than a
turn may be late. A key due within 0.2 s is waited for with no other look, and one that is late is not sent. The line takes the path of a timed
key and needs what it needs (`moving/rules.py`): no text field with the keyboard, no dialog, no risk, no strict guards.

`place #N x t` turns what comes down in steps, brings it over a place and lets it go: its middle over x, after t quarter
turns to the right, with a second pair for the one after it, `place #N x t x t` (`runtime/placing/`). Two looks in which
something came down tell the space it does that in, its grid and what is on the pile, all as geometry of a drawing: the
open space around what changed, and the largest cells that nearly all the edges fall on (`grid.py`). From there on one
look tells the pile, the shape and the place of what comes down and, once one was seen to come from there, the shape of
the next one (`reader.py`, `cells.py`, `ahead.py`). The shadow that some surfaces draw where a thing will land is told
from the pile by its color and its place. The keys of a turn go out together, then the ones that bring it aside, and each
step is seen to be done, or corrected, before the next one (`placer.py`). The space bar lets it go, or steps down where
that key does not. The planner is told how many landed where asked, why not the others, the full rows that went and the
height of each column.

Each turn on such a window tells the planner the space, the heights and up to five lines ready to send, for this one and
the next, that leave the pile lowest and most level, each with the rows it fills and the gaps it makes (`fits.py`,
`plan.py`, `words.py`). They count with how far things come down until the line runs, timed from turn to turn. What would
get to the pile before the next line can run is placed on this Mac at once by the same measure, with the one after it in
mind (`standin.py`), when a turn begins and, on a thread, between two lines, for 10 s at most (`keeper.py`). That starts
with the first line that places, or in an open-ended activity as soon as the grid is known, where nothing is let go before a
key was seen to move it. It never runs in a rehearsal, for a request that may not place, or with a text field, a dialog or
another window in front, and the planner is told how many were placed. When what a line was planned for has landed by
itself, the place is given up at once and what comes down then is placed by that measure, which is told as well. A pile
that is not as it was expected is read again from the drawing. Such a turn asks the model that answers first
(`runtime/intelligence/routing.py`), is not told how to stay on watch and is never offered to steer.

`aim #N X Y TX TY` turns what turns around the point X Y with the left and right keys until it points to TX TY
(`runtime/aiming/`); the key that lets go, when there is one, is the next line of the reply and goes out at once. What turns
is learned on the way to the first point: rows of keys towards it, a look at rest after each, and from a few poses that are
clearly apart what is behind it, how long it is and which key turns it which way. It is what goes on without a gap from the
hub outward and turns as evenly as the keys were sent, which tells it from all else that changes around it: a message over
the drawing, what goes by itself, what comes next (`dial.py`, `learning.py`). The hub is the round thing drawn at the point
or, when the point was named beside it, the one in the middle of what the first keys changed (`discs.py`). When nothing is
found it is clicked once, for a drawing that takes keys only from then on, and tried to the other side. From there on one
look tells the heading, and the number of keys comes from how far one turned it so far, corrected after each row
(`aimer.py`). What is not where it should be is learned again in the same line. The planner is told whether it points there
and how many degrees it is off; after an aim that found nothing the line stays on offer and nothing is offered to be steered.

After the key that should let go, what is held is looked at for a third of a second (`sight.py`). What goes later went by
itself. When nothing went, the key that worked before is sent, or each other one that may, once, if it carries no risk; the
one that works is told (`trigger.py`).

Once something was aimed, each turn also tells where what it holds can go, when that is round. The things that hang ahead are
the round ones of one size, learned once from the first of them, between the upright walls and under the line that goes from
wall to wall, that touch that line or others that do (`hanging.py`). What is pale or faint next to them is a figure behind
them, nothing above the line counts, and the line stays about where it was from look to look, so the edge of a message is not
taken for it. The drawing is read once nothing is on its way up, and for a little longer when fewer things show than before,
as a message may hide some (`reading.py`).

For what is held and what is drawn near it as the next one, up to three pairs of shots are told, the best first, each as
lines ready to copy: aim, key, aim, key (`shots.py`, `words.py`, `telling.py`). A shot, straight or off one wall, is worth
more the more of its color it touches with one more to go with them, and the more hangs only from those; one that would stay
near where it was let go is worth less. A pair is worth less the more shots what it leaves still needs, and what hangs only
from others needs none, so a color with no place of its own goes under one that is about to go (`pairs.py`). When one of these
lines aims, the drawing is read again right before the key: if the place is no longer free, or the color held by then no
longer fits it, the best way there is then is aimed at and told instead (`aiming.py`). A point of the planner's own is left as
it is. The line is offered in an open-ended activity, after two clicks that got nowhere with the advice that a drawing may
answer to keys, and a turn that has ways to choose from asks the model that answers first.

`hit #N x y` clicks each thing that looks like the one drawn at a point, at any place of the surface, as soon as it
shows (`runtime/reacting/`); `hit #N x y x1 y1 x2 y2` keeps to a box, and `times 30` ends after that many. The example
is read from a look taken when the line runs, or from the planner's picture when it is gone by then or something of
another color is there: its color, what is behind it, and the size of the part that has that color and how much of its
box that part fills (`likeness.py`), so a target of rings of two colors is known by its rings of one. In each look, what
lies on the way from the ground to that color and has about that size and shape is one of them, also while it fades in,
grows or is lit up under the pointer; of others of the same shape in another color none is. The pieces of that color are
told apart however many there are, as on a page full of text (`pieces.py`). Each is told from the others from look to
look (`seen.py`). One that is still there some time after its click is one that the click fell beside, or, if others
went away at once, is taken for the next one at that place and clicked once more; after that it is one that stays, and
is left alone. So something that looks the same and never answers is clicked twice at most, and is not counted as gone.
What moves is seen twice first, for the click to land where it will be, and is left alone where that is outside of the
surface or of the box. It ends after the count, 4 s with nothing new, 8
s with nothing at all, 60 s, three that stay, a stop or another window (`hitter.py`), which the app is asked about before
the next click when more than a seventh of what is looked at was drawn anew since the last one (`scene.py`). The click is the one of a timed
line: no glide, nothing waited for after it. Where the last read has a control with a risk nothing is clicked.

`hit #N x y green` looks at 64 points around one place and clicks it when most of it, or of the 32 points in its middle,
turns that color, one of ten words, so a low button is seen to turn too (`colors.py`, `turning.py`); with `times 5`, each
time. A color it has from the first look counts only after 0.35 s, as it
may be left from the click before. The line is kept when the click above it in the same reply redrew the place
(`runtime/pointfresh.py`), so several rounds fit in one reply. The planner is told how many were clicked, how many went away
and the time in the middle case, counted from halfway between the last look without it and the first one with it. The line is
told only for a request that asks for it in words of `data/lang/*.yaml: reacting`, which goes past the local selector and is
not offered to steer or to aim (`asked.py`, `telling.py`).

A point line planned on a picture survives a re-read when the surface is the same element in the same
frame and the pictured region around its points did not change, so a page that renumbers its elements
does not force the point to be planned again (`runtime/pointfresh.py`). A click on the page behind a dialog, in the
reply that closes it, goes on as a press of the control that is there then, when one of the last four reads had it at the
same place with the same name and it has no risk (`runtime/revealed.py`).

A turn that can only be seen (one clause about a surface with no names, not a task) receives the
short instructions in `data/prompts/sight.txt` and, from the tree, only what the picture shows.
Any other turn with a picture receives the planner's full instructions and the element list
(`runtime/session.py`, `runtime/planner.py`). A click or drag on a point has no control name to
judge it by, so the safety rules judge it with what is read on this Mac at that point
(`runtime/pointrules.py`, using
`runtime/pointwords.py` and `runtime/surfacewords.py`): a fresh capture of the window is read in a
region of 240 x 84 points around the point at the accurate recognition level, using every text
found or the accessibility name when there are no words; a drag is judged at its destination (and a
drag that ends where it began is judged as a click). Direct mode refuses unreadable points.
Ambiguous and out-of-window points fail. The executor rechecks the target before dispatch. A drawing surface is
never acted on without a point.

## Conventions

- Python 3.12+, type hints, small functions, short docstrings on public functions and comments
  only when they explain a non-obvious reason (see [CODE.md](CODE.md)). No dead code, TODOs or
  placeholders.
- Words and patterns per language live in `data/lang/<code>.yaml` with both `es` and `en` complete
  (Rioplatense voseo and infinitives included); every pack also carries the `guide`, `activity`,
  `realtime` and `warnings` blocks of those paths.
- Data leaves the machine only through an explicitly consented cloud planner or the provider it
  names. A screen picture also requires looking, `cloud_sees: content` and a planner that accepts
  pictures; with `look.strict: false` the sensitive content and pixel text gates are
  suspended, and `look.strict: true` turns them back on. There is no telemetry.
- Sending, deleting, paying, typing into password fields and terminals are decided by
  `runtime/safety.py`, never by a model or the judge. Confirmation and every execution stay local.
- Tests always use fakes; no new dependencies without approval.
