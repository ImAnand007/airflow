# Run the Swift app locally

`make app-plan` and `make dev-app` build and run the native Swift development client from this
checkout against the Python core in the same checkout. The app stays at
`clients/macos/build/development/Freefall.app`: it is separate from the production build, outside
any disk image, is not copied to `~/Applications`, and nothing is installed. The plan and launcher
do not read, write or create API keys or signing identities, and they clear `FREEFALL_SETUP_URL`
and `CHE_SETUP_URL` so the client starts in development mode with no setup asset downloads.

## Prerequisites

- macOS 14 or later on Apple Silicon.
- Xcode command line tools with a Swift 6 toolchain for `clients/macos/scripts/build-app.sh`.
- A checkout Python environment created with `make setup` (`uv sync --locked`), so
  `.venv/bin/python` exists.
- Optional trained packs already present under `models/` (`models/selector`, `models/prefilter`,
  `models/stt`). They are used directly from the checkout, are never copied, installed or
  downloaded by these targets, and are not modified. Without `models/selector` the live agent
  fails closed; without the packed `models/stt` the runtime can download the public speech model
  on demand, so provide the existing packs to avoid network access. `make demo` works offline
  without any packs.

The development app is compiled with `FREEFALL_DEVELOPMENT`, uses bundle identifier
`app.freefall.mac.dev`, and exclusively uses the explicit checkout variables
`FREEFALL_CORE_DIR` and `FREEFALL_CORE_PYTHON`. It never falls back to an installed core, so any
installed runtime under `~/Library/Application Support` is ignored.

## Plan and run

```sh
make app-plan
make dev-app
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

The launcher only changes `FREEFALL_CORE_DIR`, `FREEFALL_CORE_PYTHON`,
`FREEFALL_SETUP_URL` and `CHE_SETUP_URL` in the app environment. Other inherited environment
variables are left alone, and no keychain or credential file is read.

## First launch

The first launch opens the six-step guide and starts the core from the checkout. macOS asks for
the permissions the client needs as it uses them:

- Microphone and Speech Recognition for listening and transcription.
- Accessibility for the core to read and act on the front app.
- Input Monitoring for the activation key when prompted.
- Screen Recording when the client shows screen content.
- Automation when the core controls a browser.

The local bundle is ad hoc signed, so a rebuild can make macOS ask for permissions again. If
"Freefall" does not appear on its own in System Settings, add
`clients/macos/build/development/Freefall.app` with the plus button. Logs and the core connection
use the same per-user locations as the shipped client; nothing outside the checkout is installed
by `make dev-app`.
