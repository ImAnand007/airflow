# Set up Freefall on another Mac

Freefall is a voice agent for macOS. It listens in English or Spanish and works the Mac through
macOS Accessibility. Everything runs on this machine; cloud planning is optional and off until you
choose it.

## Prerequisites

- Apple Silicon Mac with macOS 14 or later. Windows and Linux are not implemented.
- Python 3.12 or 3.13, managed through [uv](https://docs.astral.sh/uv/).
- Xcode command line tools with a Swift 6 toolchain when building the Swift menu bar client or the
  native launcher.
- Optional: `gh` for the model fetch script, `llama.cpp` for the local llama.cpp planner, and the
  `release` dependency group for disk images.

A signed public release is still pending. The current path is to run from a checkout.

## Install from a checkout

```sh
git clone https://github.com/galfrevn/frx.git freefall
cd freefall
uv sync --locked
.venv/bin/python -m runtime --doctor
```

`uv sync --locked` creates `.venv` with the locked dependencies. `--doctor` checks Accessibility
permission, available language packs, provider environment variables and the default microphone. It
does not check trained model packs or Screen Recording permission.

The first launch requests the permissions the feature needs: Accessibility, Input Monitoring,
Microphone, Screen Recording and browser automation. When you start from a terminal, macOS asks for
the terminal; when you start from the app, it asks for "Freefall". If "Freefall" does not appear on
its own in System Settings, add it with the plus button from `~/Applications/Freefall.app`.

## Offline rehearsal without trained packs

A clean checkout can run the full test suite and the offline challenge runner with no models,
microphone, network, browser or real Mac actions:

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

## Model blockers

The project's own trained packs are not publicly released: the selector (`models/selector`), the
packed prefilter (`models/prefilter`) and the 8-bit speech pack (`models/stt`).
`tools/scripts/setup_models.sh` expects a `models-v1` GitHub release download through `gh` plus
public Hugging Face models. Do not assume that release is available. `data/models.yaml` has an
empty `base_url`, so the app has no default address for fetching the trained packs.

Without the trained selector, the default path and `--brain mlx` fail closed with a `BrainError`
instead of downloading a base model or silently calling the cloud. The offline rehearsal commands
above still work. Alternative explicit brains:

- `--brain local` talks to a llama.cpp server on `127.0.0.1:8177`. `tools/scripts/local_brain.sh`
  needs `brew install llama.cpp`, downloads the public Qwen3.5-2B GGUF model into `models/`, and
  serves it. This is a planner, not the trained selector.
- `--brain openrouter` uses the OpenRouter cloud planner for everything the rules do not resolve.
  It is an explicit opt-in by itself and needs `OPENROUTER_API_KEY` in Freefall's keychain entry
  or the environment.

## Run the agent

### Terminal core

```sh
.venv/bin/python -m runtime --dry-run --text "open notes"
.venv/bin/python -m runtime
```

The typed dry run still constructs a brain, so it needs an available selector or an explicit
working `--brain`; `--dry-run` shows the plan and acts on nothing. With speech, hold right Option
while speaking by default. Releasing the activation key finishes dictation. Double Escape stops the
current command; Ctrl+C quits the terminal core.

Current runtime flags:

- `--lang auto` or a code in `data/lang` (`es`, `en`).
- `--text "command"` or `--audio file.wav`: run one command and exit.
- `--dry-run`: plan and check without acting.
- `--brain mlx|openrouter|local`: local selector, cloud planner or local llama.cpp server.
- `--stt multilingual|per_language`: speech model selection.
- `--confirm dialog|deny`: ask in a dialog for final actions, or always refuse them.
- `--activation hold|wake|always`, `--hold-key KEY` (default `right_option`).
- `--no-trigger`, `--no-overlay`, `--doctor`.

### Python menu bar app

```sh
.venv/bin/python -m desktop.application.menubar
```

This starts the Python menu bar client from the checkout. The menu starts and stops listening,
selects language, activation mode, hold key and brain, shows the last transcript and error, offers
a permission grant action for missing permissions, and opens the memory file. Start is disabled
while Accessibility is missing.

### Installed launcher app

```sh
.venv/bin/python tools/packaging/build_app.py
open ~/Applications/Freefall.app
```

The builder copies the code, data and any models present into
`~/Library/Application Support/Freefall/runtime`, creates its own Python environment, and writes an
ad hoc signed launcher at `~/Applications/Freefall.app`. Run it again after code or model changes.
Logs go to `~/Library/Logs/Freefall/`. The build warns when `.venv` or `models/selector` is
missing. `--light` omits models and fetches them on first start, but only when
`data/models.lock.json` lists them and `data/models.yaml` has a `base_url` or `FREEFALL_MODELS_URL`
is set; as shipped, a light build is blocked. Rebuilding changes the app bundle, so macOS may ask
for permissions again unless a stable signing identity is configured; an ad hoc signature is for
development only. The menu shows permissions still missing.

### Swift menu bar client against a checkout

From `clients/macos`, with the core environment installed at the repository root:

```sh
export FREEFALL_CORE_DIR="$(cd ../.. && pwd)"
export FREEFALL_CORE_PYTHON="$FREEFALL_CORE_DIR/.venv/bin/python"
swift run Freefall
```

Both paths must be absolute. The client locates the installed runtime under
`~/Library/Application Support/Freefall/runtime` when these overrides are unset; the overrides take
precedence and point it directly at the checkout. It runs the interpreter with `-m runtime.server`.
`clients/macos/scripts/build-app.sh` assembles and ad hoc signs `clients/macos/build/Freefall.app`
from the client sources. `swift build` and `swift test` build and test the client; `swift run
FreefallSnapshots` renders UI snapshots without a screen or core.

## Cloud planning and account consent

Cloud planning is off by default. Without consent, requests stay local. A credential alone does
not enable cloud use: a shell key, a stored key or an account name only works when the consent
rules below accept it, and the selected account must also have a usable key or signed-in program.

Consent is resolved in this order (`runtime/cloud.py`):

1. `FREEFALL_CLOUD` when set to a recognized value: `1`, `true`, `yes`, `on` or `auto` enables;
   `0`, `false`, `no` or `off` disables.
2. The saved menu choice in the settings file: **Automatic** (`"cloud": true`) or **Only on this
   Mac** (`"cloud": false`).
3. When neither is set: naming an account in the settings file `account` field or in
   `FREEFALL_PLANNER` counts as consent, except `none` and unknown values. Account values are
   `auto`, `key`, `claude`, `chatgpt`, `gemini`, `vercel` and `none` (`openrouter` is an alias for
   `key`; `codex` is an alias for `chatgpt`). `auto` is not consent by itself: the CLI accepts it
   only with `OPENROUTER_API_KEY` stored in Freefall's keychain entry, and the Mac app sets
   `FREEFALL_REQUIRE_ACCOUNT_CHOICE=1`, so it requires an explicit account choice. Naming an
   account does not install its program or store its key; the chosen planner still fails closed if
   it is unavailable.

To enable cloud planning explicitly:

- **Mac app:** open **Settings > Intelligence**, choose a provider and complete its authorization
  (paste and verify a key, or sign in with the installed `claude` or `codex` program). Choosing and
  authorizing a provider saves the account and enables **Automatic**. To stop remote requests, turn
  on **Only on this Mac**, which keeps saved connections while blocking remote planning. A stored
  key by itself does not enable the Mac app.
- **Terminal:** store an API key in the login keychain under Freefall's service `freefall`, never in
  a project file:

  ```sh
  printf '%s\n' "your-key" | .venv/bin/python -m runtime.secrets OPENROUTER_API_KEY
  ```

  Key names are `OPENROUTER_API_KEY`, `GEMINI_API_KEY` and `AI_GATEWAY_API_KEY`. Then opt in for the
  run with `FREEFALL_CLOUD=1` and, when needed, select the account with `FREEFALL_PLANNER` (for
  example `key` for OpenRouter, `gemini` or `vercel` for their keys, `claude` or `chatgpt` for the
  signed-in programs). Storing `OPENROUTER_API_KEY` also counts as CLI consent only when
  `FREEFALL_CLOUD` does not decide and the settings file has no saved cloud choice; storing a Gemini
  or Vercel key is not consent by itself. A key present only in the shell environment is not consent
  for automatic cloud use. `FREEFALL_CLOUD=0` forces local planning for one run even after consent
  is saved.

Subscription accounts run the installed, already signed-in `claude` or `codex` program unmodified;
Freefall never reads or copies their credential files and leaves sign-in to those programs.

When cloud planning is enabled, non-private requests can include the transcript, app and window
metadata, control labels, visible text, non-secure field values and prior action lines. Private
apps and sites (banks, government and tax sites, mail, messaging, password managers, terminals)
stay local. A screen picture can leave only when looking is on (`FREEFALL_LOOK=1` or
`look.enabled`, off as shipped) and `cloud_sees` is `content`. Execution and confirmation stay
local; `runtime/safety.py` decides risky effects. See [PRIVACY.md](PRIVACY.md) for the exact egress
rules and [INTELLIGENCE.md](INTELLIGENCE.md) for accounts and budgets.

## Disk image development preview

`tools/packaging/build_dmg.py` builds, signs and notarizes a release disk image. It is a
development and release tool, not a consumer installer path:

```sh
.venv/bin/python tools/packaging/build_dmg.py --dry-run \
  --release 0.2.0 --setup-url <URL of the folder containing manifest.json>
```

- `--setup-url` (or `FREEFALL_SETUP_URL`) is required even for `--dry-run`; it must be the real
  address of a folder containing the release manifest. `--dry-run` prints commands and runs none.
- A real build needs the `release` dependency group for `dmgbuild` and the Swift 6 toolchain. Use
  `uv run --locked --group release python tools/packaging/build_dmg.py --release 0.2.0 ...`.
- Without a Developer ID identity the build uses an ad hoc signature. Without
  `FREEFALL_NOTARY_PROFILE` (which requires an identity) it skips notarization. Local ad hoc or
  unsigned images are for development only, are not accepted by Gatekeeper as a public download,
  and may ask for permissions again after a rebuild. A public release requires signing,
  notarization and published models; see [RELEASING.md](RELEASING.md).
- The app inside the image starts the installed runtime or checkout unless a setup URL serves a
  verified manifest. The current repository cannot publish that manifest with models until the
  trained packs are published. A clean checkout can still verify its own unsigned build with
  `tools/packaging/verification.py` without `--require-signed`.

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
