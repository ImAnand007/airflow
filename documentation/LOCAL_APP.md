# Run the Swift app locally

`make app-plan` prints the plan only: it does not build or run anything. `make dev-app` builds and
launches the native Swift development client from this checkout against the Python core in the same
checkout. The app stays at `clients/macos/build/development/Freefall.app`: it is separate from the
production build, outside any disk image, is not copied to `~/Applications`, and nothing is
installed. Only `make app-plan` does not read, write or create API keys or signing identities.
Once `make dev-app` launches the app and core, normal runtime behavior applies, including any
Keychain or credential access those paths perform. The plan and launch environment clear
`FREEFALL_SETUP_URL` and `CHE_SETUP_URL` so the client starts with no setup asset downloads.

## Prerequisites

- Apple Silicon Mac with macOS 14 or later.
- Xcode command line tools with a Swift 6 toolchain for `clients/macos/scripts/build-app.sh`.
- `uv` and Python 3.12 or 3.13 to create the checkout environment with `make setup`
  (`uv sync --locked`), so `.venv/bin/python` exists.
- `python3` on `PATH` because both Makefile targets invoke `tools/checks/dev_launch.py`.
- The checkout's `runtime/server.py` or `runtime/server/__main__.py` and
  `clients/macos/scripts/build-app.sh` present. `make app-plan` reports any missing prerequisite.

Model files are not downloaded by these targets. An existing Hugging Face cache or local packs
already under `models/` (`models/selector`, `models/prefilter`, `models/stt`), or fetched packs
under `~/Library/Application Support/Freefall/models`, are used as found. Without
`models/selector` the live agent fails closed. Without the packed `models/stt` and no cached
speech model, the runtime can download the public speech model on demand, which needs network
access; provide existing packs or a cache to avoid that. With `--offline`, a missing required
project pack fails closed instead of being fetched. `make demo` works offline with no packs.

## Plan and run

```sh
make app-plan
make dev-app
python3 tools/checks/dev_launch.py --dry-run --offline
python3 tools/checks/dev_launch.py --offline
```

- `make app-plan` runs `python3 tools/checks/dev_launch.py --dry-run`. It only prints the build,
  sign and launch commands, the checkout environment and any blockers. It never builds, signs,
  launches, writes files, downloads anything or removes or moves local files.
- `make dev-app` builds with
  `sh clients/macos/scripts/build-app.sh --defer-signing --development`, signs the local
  development bundle ad hoc with `/usr/bin/codesign --force --sign -`, and runs
  `clients/macos/build/development/Freefall.app/Contents/MacOS/Freefall` directly with
  `FREEFALL_CORE_DIR` and `FREEFALL_CORE_PYTHON` pointing at the checkout. It does not use
  `open`, `osascript`, disk images, destructive commands or shell interpolation.
- `--offline` is opt-in and works with `--dry-run` or a real launch. It sets
  `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`, `FREEFALL_CLOUD=0` and
  `FREEFALL_MODELS_OFFLINE=1` only in the launched child environment. It does not change the build
  or sign commands, the invoking shell or the parent process. Without the flag, the launcher does
  not add those variables.

The launcher only changes `FREEFALL_CORE_DIR`, `FREEFALL_CORE_PYTHON`,
`FREEFALL_SETUP_URL` and `CHE_SETUP_URL` in the app environment, plus the four offline variables
when `--offline` is passed. Other inherited environment variables are left alone.

`--offline` disables model hub downloads in libraries that honor the Hugging Face offline
variables, disables project model pack downloads in `runtime/models.py`, and disables the cloud
planner, forcing local planning. Existing local or fetched packs are still used. When a required
pack is missing, `runtime/models.py` raises `ModelsError` without fetching even if
`FREEFALL_MODELS_URL` or `base_url` in `data/models.yaml` is configured. The setting reads
`FREEFALL_MODELS_OFFLINE` (falling back to `CHE_MODELS_OFFLINE`, with the new name winning when
both are set). `--offline` is still not process network isolation, a firewall or a sandbox: it does
not block OS-level navigation or other network requests. The `--dry-run --offline` plan prints the
same scope and limits.

The development app is compiled with `FREEFALL_DEVELOPMENT`, uses bundle identifier
`app.freefall.mac.dev`, and exclusively uses the explicit checkout variables
`FREEFALL_CORE_DIR` and `FREEFALL_CORE_PYTHON`. It never falls back to an installed core, so any
installed runtime under `~/Library/Application Support` is ignored.

## Limits compared with the current local setup

No public release has shipped yet, and the current local paths remain checkout runs, the Python
launcher under `~/Applications`, or a local setup manifest. `make dev-app` is the development
choice for the Swift client: it builds no installer, disk image, notarized release or setup
manifest, and does not replace or update those local installs. The bundle is ad hoc signed for
local use and is not a distribution build.

The app and core still use the same per-user logs, settings and model locations as the production
client, so running them can read and write those locations. The development bundle makes no
promise of exclusion from macOS screen sharing or screen capture.

## First launch and permissions

The first launch opens the six-step guide and starts the core from the checkout. macOS asks for
the permissions the client needs as it uses them:

- Microphone for listening. The core transcribes on this Mac and does not use Speech Recognition.
- Accessibility for the core to read and act on the front app.
- Input Monitoring for the safety shortcuts (the hold-to-talk key and double Escape). It is
  mandatory, and the development app menu presents it with the other permissions and opens the
  matching System Settings pane.
- Screen Recording is optional: the client reads image controls only when it is granted.
- Automation when the core controls a browser.

Because `make dev-app` launches the bundle executable directly from the terminal, macOS can
attribute some permission prompts to the terminal or invoking process rather than to Freefall.
The local bundle is ad hoc signed, so a rebuild can make macOS ask for permissions again. If
"Freefall" does not appear on its own in System Settings, add
`clients/macos/build/development/Freefall.app` with the plus button. Nothing outside the checkout
is installed by `make dev-app`.

If the hold key does not start listening, grant Input Monitoring to Freefall (or the launching
terminal) in System Settings > Privacy & Security > Input Monitoring, then restart. See the
[Apple guide](https://support.apple.com/guide/mac-help/mchl4cedafb6/mac) for the pane. A missing
hold hotkey prevents listening instead of reverting to always listening.
