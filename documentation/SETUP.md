# Set up Airflow on a Mac

Airflow uses macOS Accessibility to control the Mac. Choose automatic speech detection or
one of 25 languages. English and Spanish have the broadest command coverage. The other
23 packs are experimental. The agent runs locally with cloud planning off by default.

## Prerequisites

- Apple Silicon Mac with macOS 14 or later. Windows and Linux are not implemented.
- Python 3.12 or 3.13, managed through [uv](https://docs.astral.sh/uv/).
- Xcode command line tools with a Swift 6 toolchain when building the Swift menu bar client or the
  native launcher.
- Node.js 24 and npm for the static site checks (`make site-check`), plus `actionlint` and
  `shellcheck` for `make lint`.
- Optional: `gh` (authenticated, run from the repository checkout) only for the verified
  trained-pack download path in `tools/scripts/setup_models.sh` / `install_models.py --download`;
  `llama.cpp` for the local llama.cpp planner; and the `release` dependency group for disk images.

A signed public release is still pending. The current path is to run from a checkout, and it works
without the model packs trained for Airflow, which are not published yet: see
[Start today](#start-today).

## Install from a checkout

```sh
git clone https://github.com/galfrevn/airflow.git
cd airflow
uv sync --locked
.venv/bin/python -m tools.checks.demo --lang en "open Notes"
.venv/bin/python -m pytest -q tests/routing/test_general.py
```

`uv sync --locked` creates `.venv` with the locked dependencies and installs no models. The offline
demo, also available as `make demo`, is the first clean-clone check: it runs the agent with fake
browser and desktop routes, with no real OS actions, models, microphone or network. The full test
suite uses fakes only as well.

## Start today

After the steps above, on a Mac with nothing else installed:

```sh
printf '%s\n' "your-openrouter-key" | .venv/bin/python -m runtime.secrets OPENROUTER_API_KEY
.venv/bin/python -m runtime --doctor
.venv/bin/python -m runtime
```

- **Everyday commands** (open an app or a site, tabs, windows, playback, volume, dictated text) run
  by local rules, with no model.
- **The rest goes to the account you chose**, if you chose one. The first line stores an OpenRouter
  key, which in the terminal counts as that choice; [another provider](#cloud-planning-and-account-consent)
  works too, also a local server. A provider in the cloud gets the text of the window in front and,
  by default, a picture of it, and charges your account: read [PRIVACY.md](PRIVACY.md) first.
  Without an account, a request the rules do not know ends with "This needs a model".
- **Speech** uses the public Parakeet model. The first start downloads it, about 2.5 GB, once. If
  that fails, or the disk is full, Airflow says so. In the terminal the program then ends: run it
  again to retry, or give it a typed command, which needs no speech model:
  `.venv/bin/python -m runtime --text "open Notes"`.
- **The local selector** (`models/selector`) is used only when it is there. With it, more commands
  are resolved on the Mac without a provider.

`.venv/bin/python -m runtime --doctor` (add `--lang es` for Spanish) checks the permissions, the
screen capture (it names the Screen Recording pane when the front window cannot be captured), the
language packs, the microphone, the local selector, the speech model and the account, and ends
with the next step. It loads and downloads nothing.

Onboarding requires three permissions: Microphone, Accessibility and Input Monitoring (mandatory
for the safety shortcuts, the hold-to-talk key and double Escape). The first-run guide lists them
with Screen Recording as a fourth, optional one. The menu presents any missing one of the three and
opens the matching System Settings pane. Screen Recording is what makes
looking work: looking is on by default (`data/fast.yaml: look.enabled`), so grant it when you want
the planner to see the window. Without it no picture is taken, the capture self-test warns, and the
agent works from control names alone; the app asks macOS for the permission when you press its
Screen Recording button. Browser automation is requested on demand, when the core first controls a browser. When
you start from a terminal, macOS asks for the terminal; when you start from the app, it asks for
"Airflow". If "Airflow" does not appear on its own in System Settings, add it with the plus
button from `~/Applications/Airflow.app`.

Since macOS 27 the permission to read and use other apps is not under Accessibility in System Settings > Privacy &
Security. In 27.0 to 27.2 it is **Device Control and Data Access**.
[macOS 27.3](https://developer.apple.com/news/?id=oqng0zjk) split that one in two: Airflow needs **System & App
Protection Override**, and the other, called **Accessibility**, is not the one. There you choose the app from a list and
macOS warns strongly, because the permission lets an app read and use the others; Airflow needs it to read the window and
click for you. Allow all apps, or Airflow works only in those you choose, and do not choose to be asked every time. The
guide and the settings say this on your macOS, and a permission given before 27.3 stays. This comes from Apple's notice,
except the + button to add an app that is not in the list, which comes from a report in a developer forum. None of it was
tried on a new installation of 27.3.

macOS applies Screen Recording, and sometimes Input Monitoring, only when the app opens again. The guide
and **Settings > General** offer **Reopen Airflow** once you went to allow one and it still reads as missing.

If the hold key does not start listening, grant
[Input Monitoring](https://support.apple.com/guide/mac-help/mchl4cedafb6/mac) to the app or
terminal you launch from and restart. A missing hold hotkey prevents listening instead of reverting
to always listening.

## Offline rehearsal

Use [focused tests](TESTING.md) for everyday work. For integration, a clean checkout can run
the full test suite and the offline challenge
runner with no models, microphone, network, browser or real Mac actions:

```sh
.venv/bin/python -m pytest -q
.venv/bin/python -m benchmark.challenges --reference
.venv/bin/python -m benchmark.challenges --reference --engine local
.venv/bin/python -m benchmark.challenges --reference --engine cloud
```

Both engine branches use a simulated planner. `--reference` checks that the known plans still reach
their expected states through the production session and safety code; it does not measure speech
recognition, model planning, visual perception or live applications. Useful additional flags:
`--quick` for rule routing, `--family`, `--lang es`, `--id`, `--list`, `--examples`, `--variation`
for the draft wording probe, and `--json` for machine-readable output. See
[CHALLENGES.md](CHALLENGES.md) for the harness details.

Two more offline measurements need no models, microphone or network:

```sh
.venv/bin/python -m benchmark.speed
.venv/bin/python tools/checks/frames.py
```

`benchmark/speed` runs the real loop, action parser and safety rules against a simulated planner,
app and executor and reports the loop's own cost; [its README](../benchmark/speed/README.md) has
the measured table and the conditions of that run. `tools/checks/frames.py` prints the median and
p95 milliseconds of the picture pipeline (thumbnail, change gate, encode) for the synthetic window
sizes.

## Model packs and install paths

The trained packs are optional and not in the repository: the selector (`models/selector`), packed
prefilter (`models/prefilter`) and 8-bit speech pack (`models/stt`). [Start today](#start-today)
says what works without them. Provide existing local packs or install packs from a verified release index when one is present.
The first offline check is `make demo` above; it needs no models. The model paths are distinct:

- **Pre-existing local packs:** a non-empty `models/<name>` folder is used directly by the runtime
  and is never downloaded or overwritten. `tools/packaging/install_models.py` prints
  `present models/<name>` and skips that pack. If `models/selector`, `models/prefilter` and
  `models/stt` exist as folders, `tools/scripts/setup_models.sh` skips its trained-pack step;
  `install_models.py` itself treats an absent or empty folder as missing.
- **Verified automatic download:** `tools/packaging/install_models.py --download` installs only
  from `data/models.release.json`. The index names a release tag and one item per pack with `id`
  equal to `unpack_to` under `models/`, `kind: archive`, `required: true`, English and Spanish
  `title`, lowercase 64-character `sha256`, positive integer `bytes`, and a URL of the exact form
  `https://github.com/<owner>/<repo>/releases/download/<tag>/<slug>-<sha8>.tar.xz`, where `<slug>`
  is the model folder name and `<sha8>` is the first eight hex characters of `sha256`. The suffix
  is `.tar.xz`; `.tgz` URLs are rejected. For each missing pack it runs
  `gh release download <tag> --dir <tempdir> --pattern <archive>`, so `gh` must be authenticated
  and run from a checkout of the repository: the script passes no `-R` and relies on `gh` inferring
  the repository. It verifies every missing archive's byte size and SHA-256 before extracting any,
  rejects unsafe or duplicate entries, symlinks and other unsupported entries, extracts into a
  staging folder, and renames it into place without clobbering local files.
- **Local archives without `gh`:** `.venv/bin/python tools/packaging/install_models.py --archives
  FOLDER` uses the same index and archive verification from a folder of downloaded `.tar.xz`
  archives, with no `gh` or network call. One of `--archives` or `--download` is required.
- **Missing release index:** without `data/models.release.json`, `tools/scripts/setup_models.sh`
  says that the packs are not published and goes on to the public models, and
  `install_models.py --download` fails before invoking `gh`. A draft app
  release or local `make dmg` build does not publish the packs or an index.
- **Runtime light-build fetch:** `runtime/models.py` fetches missing lock-listed files (`selector`,
  `prefilter` and `stt` from `data/models.lock.json`) from `data/models.yaml` `base_url` or
  `AIRFLOW_MODELS_URL` into `~/Library/Application Support/Airflow/models/<name>` (or
  `AIRFLOW_MODELS`). It verifies each file's size and SHA-256 and resumes partial `.part`
  downloads. `data/models.yaml` has an empty `base_url`, so no address is configured by default
  and a light app build (`build_app.py --light`) is refused unless `AIRFLOW_MODELS_URL` is set.
  Existing local packs take precedence.
- **Public Hugging Face models:** these are separate optional downloads, not part of the release
  index, release assets or shipped weights. The second step of `setup_models.sh`
  (`tools/packaging/publicmodels.py`) downloads with `huggingface_hub.snapshot_download` the configured multilingual speech model
  (`mlx-community/parakeet-tdt-0.6b-v3`), the per-language speech models from the language packs
  (`sahilmahendrakar/Earlybird-29M`, `moonshine-ai/moonshine-streaming-tiny-es`) and the configured
  pointer model (`inclusionAI/UI-Venus-1.5-2B`). That step uses the normal Hugging Face cache
  without Airflow checksums. At runtime the default multilingual speech model is downloaded on
  demand when the packed `models/stt` pack is absent or its marker does not match the 8-bit
  setting; the pointer model is never downloaded at locate time (`local_files_only=True`).
  Optional second-hearing models resolve through `transcription/local.py` `cached_model`, which
  prefers a complete `models/<slug>` folder installed in the runtime models root
  (`~/Library/Application Support/Airflow/models`, or `AIRFLOW_MODELS`) and then falls back to
  the existing local Hugging Face cache only (`local_files_only=True`). No backend or weight is
  installed automatically; provide a complete folder or a populated cache.

Without the trained selector the default start runs on the rules and the account you chose, and says
so once. It never downloads a base model, and nothing goes to a provider without
[consent](#cloud-planning-and-account-consent). `--brain mlx` names the selector, so it fails with a
`BrainError` when the selector is missing. Alternative explicit brains:

- `--brain local` talks to a llama.cpp server on `127.0.0.1:8177`. `tools/scripts/local_brain.sh`
  needs `brew install llama.cpp`, explicitly downloads the public Qwen3.5-2B GGUF model into
  `models/`, and serves it. Give it the path of another GGUF model to serve that one instead, with
  no download; a draft model in the same folder (a GGUF with `draft` in its name) is used to write
  faster. This is a planner, not the trained selector.
- `--brain openrouter` uses the OpenRouter cloud planner for everything the rules do not resolve.
  It is an explicit opt-in by itself and needs `OPENROUTER_API_KEY` in Airflow's keychain entry
  or the environment.

## Run the agent

### Terminal core

```sh
.venv/bin/python -m runtime --dry-run --text "open notes"
.venv/bin/python -m runtime
```

The typed dry run still reads the front window through Accessibility, so it needs that permission. A
typed command follows the same path as a spoken one: rules, the local selector when it is
installed, then the account you chose; a dry run asks no provider. `--dry-run` shows the plan and acts on nothing, but it is not
a clean-clone check; use the offline demo above for that. What the terminal prints hides names and typed text
(`open_app "…"`); `AIRFLOW_LOG=full` before the command shows them, and keeps them in the logs of that run too. A typed `--text` without `--dry-run` also
installs and requires the Input Monitoring guards (double Escape and stop-on-input), like the live
agent. With speech, hold right Option while speaking by default. Releasing the activation key
finishes dictation. Double Escape stops the current command; Ctrl+C quits the terminal core.

Current runtime flags:

- `--lang auto` or the code of any of the 25 packs in `data/lang` (`es`, `en`, `pt`, ...).
- `--text "command"` or `--audio file.wav`: run one command and exit; without `--dry-run`, requires
  the healthy stop guards.
- `--dry-run`: plan and check without acting; requires Accessibility and a brain, and skips the
  stop guards.
- `--brain mlx|openrouter|local`: local selector, cloud planner or local llama.cpp server.
  `AIRFLOW_BRAIN` also accepts any account of `data/providers.yaml` (`gemini`, `groq`, `ollama`,
  ...) or a vendor with its model (`groq:some-model`).
- `--stt multilingual|per_language`: speech model selection.
- `--confirm direct|dialog|deny` runs actions immediately by default, including sending, deleting,
  payments, installation, passwords and terminal input. Choose `dialog` to review each classified
  risk or `deny` to refuse those actions.
- `--activation hold|wake|always`, `--hold-key KEY` (default `right_option`).
- `--no-trigger`, `--no-overlay`, `--doctor`.

### Live conversation

The saved `conversation` preference (`off`, the default, or `gemini` or `openai`) replaces the
command loop with a continuous audio conversation. The Mac client sets it in **Settings > Live
conversation**; a client can also set it with `settings_set`, or it is written in the settings file.
Store the backend's key in Airflow's keychain entry (`GEMINI_API_KEY` for Gemini Live,
`OPENAI_API_KEY` for OpenAI Realtime) and allow the microphone; without a key or the microphone the
core leaves a warning and runs the ordinary loop. Changing `conversation` while listening restarts
the listening path at once (`runtime/settingslive.py`, `runtime/service.py: restart`). While it
runs, the microphone audio and the pictures it takes go to that provider; this is a separate
connection from the planner, chosen by the `conversation` setting and its key. The Gemini model is
named in `data/realtime.yaml` (`gemini-live-1`); the OpenAI model ships as `gpt-realtime` in
`data/realtimeopenai.yaml`. A long task the conversation delegates runs on a worker thread through
the cloud planner while the conversation keeps talking, and its result returns without the plan's
answer text. Both backends are implemented and unit tested over fake sockets; live verification
against the services is pending.

### App notes

A standing preference for one app is kept by saying it there ("always save it in Downloads") or with:

```sh
.venv/bin/python -m runtime.appnotes add "Notes" "write the date first"
.venv/bin/python -m runtime.appnotes list
```

The planner is given the notes of the app in front as preferences, never as permission to send,
delete, pay or install. `remove "<app>"` drops one app's notes and `clear` drops all of them.

### Another agent over MCP

`.venv/bin/python -m runtime.mcp --live` serves observe, task, action and stop tools over the
Model Context Protocol on standard input and output; without `--live` it observes and
checks actions without carrying them out. See [MCP.md](MCP.md) for the client registration and the safety rules.

### Python menu bar app

```sh
.venv/bin/python -m desktop.application.menubar
```

This starts the Python menu bar client from the checkout. The menu starts and stops listening,
selects language, activation mode, hold key and brain, and saves the selected language with the
other preferences so it is restored on the next start. It shows the last transcript and error,
offers a permission grant action for missing permissions, and opens the memory file. Start is
disabled while Accessibility is missing.

### Installed launcher app

```sh
.venv/bin/python tools/packaging/build_app.py
open ~/Applications/Airflow.app
```

The builder copies the code, data and any models present into
`~/Library/Application Support/Airflow/runtime`, creates its own Python environment, and writes an
ad hoc signed launcher at `~/Applications/Airflow.app`. Run it again after code or model changes.
Logs go to `~/Library/Logs/Airflow/`. The build warns when `.venv` or `models/selector` is
missing. `--light` omits models and fetches them on first start, but only when
`data/models.lock.json` lists `selector` and `prefilter` and `data/models.yaml` has a `base_url`
or `AIRFLOW_MODELS_URL` is set; as shipped, `base_url` is empty and a light build is refused. The
fetch checks every file against `data/models.lock.json` with size and SHA-256 and resumes partial
`.part` downloads. Rebuilding changes the app bundle, so macOS may ask
for permissions again unless a stable signing identity is configured; an ad hoc signature is for
development only. The menu shows permissions still missing.

### Swift menu bar client against a checkout

From the repository root, with or without the model packs:

```sh
make app-plan
make dev-app
```

`make app-plan` prints the build, sign and launch plan without building or launching; `make dev-app`
builds and launches the development app under `clients/macos/build/development/Airflow.app`
against the checkout core. See [LOCAL_APP.md](LOCAL_APP.md) for prerequisites, first launch,
limits and offline mode. For an offline launch, pass `--offline` to the launcher:
`python3 tools/checks/dev_launch.py --offline` sets the Hugging Face offline variables,
`AIRFLOW_MODELS_OFFLINE=1` and `AIRFLOW_CLOUD=0` in the launched app, so missing packs are not
fetched and cloud planning stays off; it is not process network isolation.

Production builds prefer an installed core under `~/Library/Application Support/Airflow` over
`AIRFLOW_CORE_DIR` and `AIRFLOW_CORE_PYTHON`; the overrides apply only when no installed core is
usable. The development app always uses the explicit checkout variables `AIRFLOW_CORE_DIR` and
`AIRFLOW_CORE_PYTHON` (both absolute paths) and never falls back to an installed core. It starts
with `AIRFLOW_SETUP_URL` and `CHE_SETUP_URL` omitted, so setup asset downloads are skipped; do
not set either variable to an empty string, since an empty value is treated as an invalid address
rather than as unset. `clients/macos/scripts/build-app.sh` assembles and ad hoc
signs `clients/macos/build/Airflow.app` from the client sources. `swift build` and `swift test`
build and test the client; `swift run AirflowSnapshots settings-general` renders the UI snapshots
without a screen or core, one plate per surface, taking a name prefix as its first argument.

## Local checks and tool prerequisites

From the repository root after `make setup` (`uv sync --locked`):

- `make demo` runs the offline demo with fake browser and desktop routes.
- `make test` runs the Python test suite.
- `make lint` requires `actionlint` and `shellcheck` on `PATH` (CI installs `actionlint` v1.7.12
  with `go install github.com/rhysd/actionlint/cmd/actionlint@v1.7.12`) plus the `.venv` from
  `make setup`.
- `make swift-test` requires Xcode command line tools with a Swift 6 toolchain.
- `make site-check` runs the site lint, `next typegen`, typecheck and build in that order. Install
  the site dependencies once from the lockfile with `npm ci` in `site/` (Node.js 24 as in CI); the
  target does not install them automatically. `next typegen` must run before `tsc --noEmit` on a
  clean checkout so the Next.js route types exist.
- `make ci` runs `lint`, `test`, `swift-test` and `site-check`, so it needs all of the above.

## Cloud planning and account consent

Cloud planning is off by default. Without consent, requests stay local. A credential alone does
not enable cloud use: a shell key, a stored key or an account name only works when the consent
rules below accept it, and the selected account must also have a usable key or signed-in program.

Consent is resolved in this order (`runtime/cloud.py`):

1. `AIRFLOW_CLOUD` when set to a recognized value: `1`, `true`, `yes`, `on` or `auto` enables;
   `0`, `false`, `no` or `off` disables.
2. The saved choice in the settings file: `"cloud": true` (**Automatic** in the Python menu bar app)
   or `"cloud": false` (**Only on this Mac** there). An explicit `"cloud": false` keeps planning
   local even when an account is named or a stored key exists. Changing only `account` keeps that
   saved `cloud` choice, so an explicit off stays off; `account: none` saves `cloud: false`.
3. When neither is set: naming an account in the settings file `account` field or in
   `AIRFLOW_PLANNER` counts as consent, except `none` and unknown values. Account values are
   `auto`, `none`, any vendor of `data/providers.yaml` (`key`, `gemini`, `vercel`, `openai`,
   `anthropic`, `deepseek`, `groq`, `xai`, `mistral`, `together`, `fireworks`, `cerebras`,
   `nvidia`, `huggingface`, `local`, `ollama`, `lmstudio`, `vllm`, `compatible`), a vendor with
   its model (`groq:some-model`), `claude` or `chatgpt` (`openrouter` is an alias for `key`;
   `codex` is an alias for `chatgpt`). `auto` is not consent by itself: in the terminal it counts
   only with `OPENROUTER_API_KEY` stored in Airflow's keychain entry (a shell key alone is not
   consent), and the Mac app sets `AIRFLOW_REQUIRE_ACCOUNT_CHOICE=1`, so it requires an explicit
   account choice. Naming an account does not install its program or store its key; the chosen
   planner still fails closed if it is unavailable.

To enable cloud planning explicitly:

- **Mac app:** open **Settings > Providers**, choose a provider from `data/providers.yaml`
  (OpenRouter, Gemini, Vercel AI Gateway, Anthropic, OpenAI, DeepSeek, Groq, xAI, Mistral,
  Together, Fireworks, Cerebras, NVIDIA, Hugging Face, a local server such as Ollama, LM Studio or
  vLLM, a server compatible with the OpenAI API, or Claude or ChatGPT through the installed
  program) and complete its authorization (paste and verify a key, or sign in on the program).
  Choosing and authorizing a provider saves the account and enables cloud planning. To stop remote
  requests, right-click the provider in use and choose **Disconnect from Airflow**: planning goes
  back to this Mac and a stored key is removed. To keep the key, quit the app and set
  `"cloud": false` in `~/Library/Application Support/Airflow/settings.json`; choosing a provider
  turns it on again. A stored key by itself does not enable the Mac app.
- **Terminal:** store an API key in the login keychain under Airflow's service `airflow`, never in
  a project file:

  ```sh
  printf '%s\n' "your-key" | .venv/bin/python -m runtime.secrets OPENROUTER_API_KEY
  ```

  Each vendor stores its key under its own variable: `OPENROUTER_API_KEY`, `GEMINI_API_KEY`,
  `AI_GATEWAY_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GROQ_API_KEY` and so on, all named
  in `data/providers.yaml` (`HF_TOKEN` for Hugging Face, `COMPATIBLE_API_KEY` for a compatible
  endpoint, and no key for a local server). Then opt in for the
  run with `AIRFLOW_CLOUD=1` and, when needed, select the account with `AIRFLOW_PLANNER` (for
  example `key` for OpenRouter, `gemini` or `vercel` for their keys, `claude` or `chatgpt` for the
  signed-in programs). Storing `OPENROUTER_API_KEY` also counts as CLI consent only when
  `AIRFLOW_CLOUD` does not decide and the settings file has no saved cloud choice; an explicit
  `"cloud": false` keeps that stored key from enabling cloud use, and storing a Gemini or Vercel key
  is not consent by itself. A key present only in the shell environment is not consent for
  automatic cloud use. `AIRFLOW_CLOUD=0` forces local planning for one run even after consent is
  saved.

Subscription accounts run the installed, already signed-in `claude` or `codex` program unmodified;
Airflow never reads or copies their credential files and leaves sign-in to those programs.
Subscription planners receive text only, never a screen picture.

Saved settings apply while the core runs: speak replies, look always, idle release, language, hold
key, activation and conversation take effect without a relaunch (`runtime/settingslive.py`), and a
change to conversation, activation, hold key or language restarts the listener at once
(`runtime/service.py: restart`). A change to the account or the cloud consent re-resolves the judge
that decides whether always-listening speech was addressed (`runtime/addressing.py:
ConnectedJudge`).

When cloud planning is enabled, requests can include the transcript, app and window
metadata, control labels, visible text, non-secure field values and prior action lines. For long
tasks only, action history above 80 lines is bounded to an 80-line window (the first 6 and last 74
lines, with a marker for omitted actions); other requests send their full history. Looking is on by
default (`AIRFLOW_LOOK=0` turns it off for one run): when it is on and
`cloud_sees` is `content`, every turn of a cloud planner that accepts a picture carries one picture of
the window in front. The live conversation follows the saved `look_always` choice and sends
the window as it changes. A vendor marked
`vision: unknown` is sent the picture once and remembered as text-only for the session if it
rejects it. With `look.strict: false` (the shipped setting) the
sensitive content check and the pixel text check do not block that picture, so text visible only
in the pixels can leave the Mac. Setting
`look.strict: true` in `data/fast.yaml` restores those gates. Subscription programs (`claude` and `chatgpt`) are
text-only, and the picture a planner on a server of this Mac may be given stays on the Mac. The exact window, process and document
are verified before a capture and again before it is sent. Execution and risk classification stay
local; `runtime/safety.py` decides risky effects. See [PRIVACY.md](PRIVACY.md) for the exact egress
rules and [INTELLIGENCE.md](INTELLIGENCE.md) for accounts and budgets.

## Disk image development preview

`tools/packaging/build_dmg.py` builds, signs and notarizes a release disk image. It is a
development and release tool, not a consumer installer path:

```sh
.venv/bin/python tools/packaging/build_dmg.py --dry-run \
  --release 0.2.0 --setup-url <URL of the folder containing manifest.json>
```

- `--setup-url` (or `AIRFLOW_SETUP_URL`) is required even for `--dry-run`; it must be the real
  address of a folder containing the release manifest. `--dry-run` prints commands and runs none.
- A real build needs the `release` dependency group for `dmgbuild` and the Swift 6 toolchain. Use
  `uv run --locked --group release python tools/packaging/build_dmg.py --release 0.2.0 ...`.
- Without a Developer ID identity the build uses an ad hoc signature. Without
  `AIRFLOW_NOTARY_PROFILE` (which requires an identity) it skips notarization. Local ad hoc or
  unsigned images are for development only, are not accepted by Gatekeeper as a public download,
  and may ask for permissions again after a rebuild. A public release requires signing,
  notarization and published models; see [RELEASING.md](RELEASING.md).
- The app inside the image prefers an installed core when present and otherwise falls back to a
  checkout, unless a setup URL serves a verified manifest. The current repository cannot publish
  that manifest with models until the trained packs are published. A clean checkout can still
  verify its own unsigned build with `tools/packaging/verification.py` without `--require-signed`.

## What is deliberately left out of the repository

Captured screens, training data and voice recordings stay on the developer's Mac. The custom model
packs are not in the repository, and the two models trained for it use only data that passes the
publication filter (`training/public.py`). Tests use fakes only and never touch the screen,
microphone, network or installed apps.

## Where to read more

- [`../README.md`](../README.md): product overview, architecture and setup limits.
- [`PRIVACY.md`](PRIVACY.md): what can leave the Mac and how to turn it off.
- [`SECURITY.md`](SECURITY.md): threat model and safety gate.
- [`CHALLENGES.md`](CHALLENGES.md): offline challenge runner and reports.
- [`RELEASING.md`](RELEASING.md): runtime, core, manifest, signing and notarization.
- [`../clients/macos/README.md`](../clients/macos/README.md): Swift client and first launch.
- [`DECISIONS.md`](DECISIONS.md): accepted decisions; [`ARCHITECTURE.md`](ARCHITECTURE.md): code map.
- [`../AGENTS.md`](../AGENTS.md): rules for anyone (person or agent) changing the code.
