<img src=".github/assets/banner.png" width="100%" alt="Freefall. A voice agent that acts on your computer while you are still speaking. Multilingual.">

<p align="center">
  <a href="LICENSE"><img src="https://shieldcn.dev/badge/license-Apache%202.0.svg?logo=lu:Scale&variant=secondary&mode=dark&font=geist" alt="Apache 2.0 license" /></a>
  <img src="https://shieldcn.dev/badge/runtime-Python%203.12.svg?logo=python&variant=secondary&mode=dark&font=geist" alt="Runtime in Python 3.12" />
  <img src="https://shieldcn.dev/badge/languages-multilingual.svg?logo=lu:Languages&variant=secondary&mode=dark&font=geist" alt="Multilingual" />
</p>

# Freefall

Freefall is an open-source voice agent for macOS. It can start working through macOS Accessibility
while you speak. It requires macOS 14 or later on Apple Silicon. The menu bar client uses Swift in
`clients/macos/`. A signed macOS release is pending.

**Use it to** open apps, folders, known sites, and web or in-site searches; press controls, type
into fields, scroll, copy, and follow changes in the front window; write and save notes, use media
controls, or speak consecutive sentences that act on the screen left by the previous one.

## Languages and control

- **Speech** uses one multilingual model. Select Automatic or choose a spoken language in Settings.
  English and Spanish have the widest coverage, including Rioplatense voseo in Spanish.
  The other 23 [language packs](data/lang/) are experimental. They cover common commands, stop
  phrases, control labels, confirmations and action feedback. The settings interface and standalone
  speech models remain English and Spanish. Short commands can be ambiguous across languages.
  With an experimental language selected, the default engine can retry an unrecognized command
  once in that language using local Whisper weights if memory permits. Retrying adds latency.
  Automatic detection keeps its existing second pass. Recognized negations skip the retry.
- **Long tasks** can earn more turns after new observed effects. Explicit caller limits, action,
  time and cost limits still apply. Progress on a custom canvas may require enabling Look.
- **Activation:** hold right Option while speaking by default, use a wake phrase, or listen continuously. Change it in the menu or with `--activation`.
- **Stop** the current command with two presses of Escape. Releasing the activation key finishes dictation and can start an action. Ctrl+C quits the terminal core.

## Optional cloud planning

Freefall is local-first: rules and the local selector run on the Mac. Cloud planning is opt-in and
off by default; without explicit consent, requests stay local.

- **Only on this Mac** saves `"cloud": false` and keeps planning local even if an account is named
  or a key is stored. **Automatic** (`"cloud": true`) allows escalation when the local model cannot
  finish, and a planner account selects the destination. With Automatic cloud planning enabled,
  requests identified as a task, or workable only by sight (looking on and `cloud_sees: content`),
  skip the local selector and go to the cloud planner unless private.
- Five planner options are available: `key` (OpenRouter API key), `gemini` (Gemini API key) and
  `vercel` (Vercel AI Gateway key), stored in the login keychain (service `freefall`), plus
  `claude` and `chatgpt`, which run the already signed-in `claude` or `codex` subscription CLI.
  `auto` tries the stored OpenRouter key, Claude, then ChatGPT; `none` turns remote planning off.
- With no saved cloud choice and `FREEFALL_CLOUD` unset, naming an account counts as consent, except
  `none` and unknown values; `auto` counts in the terminal only when `OPENROUTER_API_KEY` is stored
  in Freefall's keychain entry, and the Mac app requires an explicit account choice. A key only in
  the shell environment, or a stored Gemini or Vercel key, is not consent by itself. Automatic
  escalation also requires the trained local selector.
- `FREEFALL_CLOUD=1`, `true`, `yes`, `on` or `auto` enables cloud planning for one run;
  `0`, `false`, `no` or `off` forces local planning even after consent is saved.
- **Actions run immediately by default.** Sending, deleting, paying, installing, entering
  passwords and running terminal commands can take effect without a second prompt. Check the
  destination before speaking. Press Escape twice to stop remaining actions. This cannot undo
  an action already taken. The CLI also supports `--confirm dialog` and `--confirm deny`.

### Privacy when cloud planning is enabled

Each request to an enabled planner can include text: the command transcript and language, the app
name, for a non-private page its address, and, in the default `cloud_sees: content` mode, the window
title, element labels, visible text, non-secure field values and external link hosts. In `content`
mode, prior action lines and their outcomes are sent with their arguments (typed text, opened paths
and URLs, questions), except that a successful `copy` result is not included for the cloud path; log
redaction does not apply to planner requests. For long tasks only, action history above 80 lines is
shown as the first 6 and last 74 lines of an 80-line window, with a marker saying how many earlier
actions are not shown; other requests send their full action history. Matching values from `me.yaml`
(four or more characters) and spoken passwords recognized by phrase-based masking in that request
are replaced with their placeholders before sending, including inside action lines. Card-like
numbers and sensitive phrases are not filtered out of ordinary `content` mode text; add apps and
sites that must never be shown to the private lists. Audio and secure-field values are never sent.
Private apps and sites (banks, government and tax sites, mail, messaging, password managers,
terminals, and any added in settings)
keep their content local: the planner receives at most the app name and a notice that the place is
private, never its window title, address, elements, visible text or page text. Prior action lines
are dropped while a private place is in front (only exact runtime hints remain), and those leading
lines stay hidden if the task later leaves it.

A password said aloud that phrase-based masking recognizes is masked as `{secret.N}` before any
rule, model, report or log sees it and is typed only into a password field. Masking is phrase-based, so it cannot cover a value spoken before its type is
identified, including in a partial transcript sent while you are still speaking.

Looking is off by default. It can be enabled in the app settings or with `FREEFALL_LOOK=1` (`0`
turns it off for one run). When cloud planning is enabled by consent, looking is on, and
`cloud_sees` is `content`, a vision-capable API or gateway planner (`key`, `gemini`, or `vercel`)
can also receive a picture on turns that need it: cropped to the page's drawing surface or the
window, one pixel per point, marked with rulers and a grid, and not blurred or redacted inside, up
to 16 pictures per request. Capture is refused for private places, credential controls, card-like
numbers or sensitive phrases (including text visible only in the pixels), or when the exact app,
window or document changes before sending; it is checked again on a fresh read before sending.
Subscription CLI planners (Claude and ChatGPT) are text-only and never receive a picture, and a
local planner never receives one. A sight draft (`draft.sight`, on by default in `data/fast.yaml`
and independent of `draft.enabled`) can send an unredacted picture and the current partial
transcript to a vision-capable API or gateway planner (`key`, `gemini`, or `vercel`) while you are
still speaking, before the final command is known. It requires cloud planning enabled by consent,
looking on, `cloud_sees: content`, a non-private front, and an unchanged picture that passes the
capture checks above. Cancelling, replacing or not using the command later does not retract what
was already sent. See the [privacy notes](documentation/PRIVACY.md) for what can leave the Mac.
A click or drag on a picture point, including on a page's drawing surface, is judged by the words
read locally at that point. Direct mode rejects unreadable, ambiguous and out-of-window
points and checks the target again before acting. `cloud_sees: controls` in `data/fast.yaml` sends no
picture, omits the window title, visible texts, field values, OCR elements and content-bearing
element labels, and returns no page text for `read`; it still sends the command transcript, app name
and page address. Prior action history is reduced to action verbs with element ids (both ids for a
drag) and exact runtime hints; arguments, outcomes and drag effects are not sent, and malformed or
unrecognized lines are dropped. Tasks that need screen names or `read` do not work in controls mode.

Default session logs keep timings, outcomes, action verbs, element ids and kinds, and app names,
while omitting transcripts, generated text, action details, target labels and quoted action
arguments (only quoted arguments are masked, so unquoted words such as `key` combinations stay).
`FREEFALL_LOG=full` keeps those words and target labels in session logs, and `FREEFALL_TRACE`
writes planner text for development. See [privacy notes](documentation/PRIVACY.md).

## Setup

Requirements: macOS 14 or later on Apple Silicon, Python 3.12 or 3.13, and [uv](https://docs.astral.sh/uv/).

```sh
git clone https://github.com/galfrevn/freefall.git freefall
cd freefall
uv sync --locked
.venv/bin/python -m tools.checks.demo --lang en "open Notes"
.venv/bin/python -m pytest -q tests/routing/test_general.py
```

The offline demo (also `make demo`) is the first clean-clone check: it prints the local router's
action lines using fake browser and desktop fixtures, with no real OS actions, models, microphone
or network. See [testing](documentation/TESTING.md) for focused checks with fakes. See [setup](documentation/SETUP.md) for local
setup from a checkout and development checks.

For the live agent, `.venv/bin/python -m runtime --doctor` checks Accessibility permission,
language packs, provider environment variables and the default microphone. Onboarding requires
three permissions: Microphone, Accessibility and Input Monitoring (for the hold-to-talk key and
double Escape). Screen Recording and browser automation are optional and requested on demand:
screen pixels are read only when Screen Recording is granted, and macOS asks for browser
automation when the core first controls a browser. The menu shows any missing permission and opens
the matching System Settings pane.

A typed `--dry-run` still requires Accessibility permission and a local brain (the trained
selector or a local `--brain`), because it reads the front window and builds a planner before
planning without acting; remote `--brain` values are rejected, and `--brain local` is accepted only
for a trusted local endpoint. It is not a clean-clone smoke test. A typed `--text` without
`--dry-run` also installs and requires the Input Monitoring guards (double Escape and stop-on-input),
like the live agent. `tools/packaging/build_app.py` builds the menu bar app;
`tools/scripts/local_brain.sh` starts a local llama.cpp planner for `--brain local` (needs
`llama.cpp` and downloads Qwen3.5-2B).

For the Swift menu bar client against a checkout, run from the repository root once model packs
are present:

```sh
make app-plan
make dev-app
```

`make app-plan` prints the build and launch plan without building or launching; `make dev-app`
builds and launches the development app against the checkout core. See
[LOCAL_APP.md](documentation/LOCAL_APP.md) for prerequisites, first launch and offline mode
(`python3 tools/checks/dev_launch.py --offline`, which sets the offline variables only in the
launched child, disabling model hub and project pack downloads and the cloud planner there; missing
required packs fail closed). `clients/macos/` also builds and tests the client with
`swift build` and `swift test`.

You can [build and verify an offline disk image](documentation/OFFLINE_IMAGE.md) from trusted
local artifacts. The installer includes everything needed for first-run setup. The app carries
an ad hoc signature for local use. Public distribution requires Developer ID signing and
notarization. Cloud planning and network preferences still apply after installation.

**Model packs and setup limits:** A clean clone can install the Python environment, run the
offline demo and run tests, but the trained packs needed for the live local agent are not in the
repository: the selector (`models/selector`), packed prefilter (`models/prefilter`), and 8-bit
speech pack (`models/stt`). Provide existing local packs or install packs from a verified release
index when one is present. Without the trained selector, the default path and `--brain mlx` fail
closed instead of calling the cloud.

- **Pre-existing local packs:** a non-empty `models/<name>` folder is used directly and is never
  overwritten by the installer. `tools/scripts/setup_models.sh` rejects symlinks, non-directory
  folders and partial packs or folders with no weight file, then runs its trained-pack step if any
  of `models/selector`, `models/prefilter` and `models/stt` is missing or empty, or if
  `data/models.release.json` exists. It skips that step only when all three exist as non-empty
  folders with weights and the release index is absent. When it runs, `install_models.py` reports
  existing non-empty packs as present and installs only missing ones.
- **Verified automatic install:** `tools/packaging/install_models.py` installs only from a valid
  `data/models.release.json` index. For each missing pack, `install_models.py --download` downloads
  its `<slug>-<sha8>.tar.xz` archive (not `.tgz`) from the tag in the index with
  `gh release download`, using the repository `gh` resolves from the checkout, then checks the
  archive's byte size and SHA-256 before safe extraction without clobbering local files. Without
  that index, `install_models.py` fails with a missing-index error before running `gh`; when
  `setup_models.sh` invokes that step without the index, it stops there before the public model
  fetch. `install_models.py --archives FOLDER` installs the same verified `.tar.xz` archives from
  a local folder without `gh` or network access.
- **Runtime light-build fetch:** `runtime/models.py` can fetch the lock-listed files from
  `data/models.yaml` `base_url` or `FREEFALL_MODELS_URL` with per-file size and SHA-256 checks.
  `base_url` is empty, so no fetch address is configured by default and `build_app.py --light` is
  refused unless `FREEFALL_MODELS_URL` is set.
- **Public Hugging Face models:** these are separate optional downloads, not part of the release
  index. When `setup_models.sh` reaches that step, it fetches the public default speech model, the
  per-language speech models and the configured pointer model. At runtime the default speech model
  can be downloaded on demand when the packed speech pack is absent or does not match the 8-bit
  setting; the pointer model loads only from the local Hugging Face cache, and optional
  second-hearing models use a complete installed model folder in Freefall's models root when
  present, then fall back to the local Hugging Face cache, without downloading at runtime.

## Architecture

```text
mic -> transcription/ -> runtime/live.py -> runtime/fast.py (rules, no model)
  -> action/ (prefilter + small local selector) -> runtime/vision.py (window text when needed)
  -> opt-in cloud planner (when consented) -> runtime/executor.py -> runtime/safety.py (risk classification)
```

Action lines from `runtime/actions.py` are the contract between decision layers and the executor.
Language-specific words live in `data/lang/`, and the Swift client in `clients/macos/` talks to the
Python core over JSON lines. See [architecture](documentation/ARCHITECTURE.md).

## Useful links

- [Documentation by task](documentation/README.md)
- [Setup](documentation/SETUP.md) and [use cases](documentation/USE_CASES.md)
- [Architecture](documentation/ARCHITECTURE.md) and [contributing](documentation/CONTRIBUTING.md)
- [Privacy](documentation/PRIVACY.md), [security](documentation/SECURITY.md) and [third-party notices](documentation/THIRD_PARTY.md)
- [Project rules](AGENTS.md) and [source repository](https://github.com/galfrevn/freefall)

## License and notices

Freefall is licensed under Apache-2.0 (see [LICENSE](LICENSE)); MIT terms are in [LICENSE-MIT](LICENSE-MIT). Third-party code, models, fonts, and licenses are in [documentation/THIRD_PARTY.md](documentation/THIRD_PARTY.md); code under `vendor/` keeps its own license.
