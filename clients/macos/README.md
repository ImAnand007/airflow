# Airflow for macOS

A menu bar client for macOS 14 or later. It starts the Python core as a child and exchanges
UTF-8 JSON lines over pipes. Listening, execution and safety decisions belong to the core.

- `AirflowProtocol` validates records and frames incoming bytes before decoding.
- `AirflowCore` locates the runtime, owns the pipes and publishes session snapshots.
- `AirflowSetup` verifies downloads, installs releases and reports progress without AppKit.
- `AirflowUI` renders localized menu, practice, settings and bubble views from session snapshots; the
  bubble has sixteen states (`Sources/AirflowUI/Bubble/`) and the menu bar panel six
  (`Sources/AirflowUI/Panel/`).
- `Airflow` renders those values with AppKit and SwiftUI and sends user choices back.
- `AirflowSnapshots` renders the same views without starting the app, core or downloads.

The click-through overlay shows rings, circles, boxes, underlines, highlights, arrows and text
beside controls. Notes appear beside a control or stack above the transcript on the main screen.
Each mark and note expires independently: `ms` overrides the default of six seconds for drawings
and five for notes. The client keeps the newest 24 marks and four notes, fades them out on
`clear`, and schedules no overlay refresh when nothing is pending.

The settings window (`Sources/AirflowUI/Settings/`, `Preferences.swift`) is 1080 by 716 points: a
sidebar with a search field and fourteen pages in four groups. **You** holds General, Your details,
Notes per app, Routines and Learned; **How I work** holds Behavior, Screen and Privacy; **Intelligence**
holds Account and model, Providers and Live conversation; **This Mac** holds Local models, Usage
and metrics and About. Paragraphs are wrapped by the client's own `FlowText`
(`Sources/AirflowUI/FlowText.swift`), which breaks them greedily, word by word, where the design's
browser breaks them.

## First launch

Airflow opens the six-step guide on first launch, and again until you close it once. It lists the
four permissions, with Screen Recording optional: grant Microphone, Accessibility and Input
Monitoring, then practice with the on-screen key, Space or right Option. Press Escape twice to stop.
Practice uses simulated pages and local responses. The last step offers to connect a model, choose
another account or stay on this Mac. Reopening **How to use** stops the listener
before the window appears. Closing with Command-W restores the previous listening mode.

The bottom strip shows overall progress and estimated time left. Pause and
resume there, or retry after reconnecting or freeing space. Closing the window keeps downloads
running. Choose **Start** at the end of the guide to start listening once the core is ready.
The cloud opens a panel with the last command, current steps and settings shortcuts.
Choose **Settings > Local models** to fetch optional downloads or check for updates. The profile
editor saves flat fields in `~/Library/Application Support/Airflow/me.yaml`, preserving other
keys, and asks the core to read it again (`profile_reload`).

## Releases

Set the `AirflowSetupURL` string in the app's Info.plist to a trusted HTTPS folder containing
`manifest.json`, or set `AIRFLOW_SETUP_URL` in the environment to override it. With neither set,
the client skips setup downloads and starts the installed runtime or checkout directly.

The manifest supplies relative URLs and SHA-256 digests. Under `~/Library/Application Support/Airflow`,
verified files and extracted folders replace their destinations atomically. `installed.json` maps
item IDs to their installed digests. Each launch checks the manifest but skips matching items
whose destinations still exist. A partial download can resume on hosts that support byte ranges.

To try a trusted local release, use a test account: it installs into the same location as a
published release. In the folder containing the manifest and its payloads, run:

```sh
python3 -m http.server 8000 --bind 127.0.0.1
```

In another terminal, from `clients/macos`:

```sh
AIRFLOW_SETUP_URL=http://127.0.0.1:8000/ swift run Airflow
```

Plain HTTP is limited to loopback. If the server ignores a range, the download starts over.

## Build and test

From `clients/macos` with a Swift 6 toolchain:

```sh
swift build
swift test
swift run AirflowSnapshots settings-general
```

The gallery renders one plate per surface (settings pages, panel states, bubble states and the
guide) and takes a name prefix as its first argument, so `settings-general` writes only that plate.
It writes 2x PNGs into `build/snapshots/`. The static renderer uses a neutral desk
behind the glass, settled words and a stationary aura. The live client uses the system
ultra-thin material, a white tint in light mode and charcoal with light text in dark mode.
The design tests pin a portable subset of the artboard measurements and shared CSS values;
they do not need the original design directory.

Tests run without a screen or the Python runtime. They use an in-memory peer and a small shell
child. Update the [protocol](../../documentation/PROTOCOL.md) and
[shared examples](../../protocol/fixtures/messages.json) together. Tests read those examples
directly, including the handshake used by the shell child.

## Production launcher

`swift run Airflow` runs the production client. From `clients/macos`, `scripts/build-app.sh`
assembles and signs the client-only production bundle at `build/Airflow.app` with bundle
identifier `app.airflow.mac`, using `../../tools/packaging/signing.py` unless `--defer-signing` is
passed.

Production lookup checks installed runtimes first, under
`~/Library/Application Support/Airflow/runtime` and then legacy
`~/Library/Application Support/che/runtime`. Under each runtime it checks `bin/python3`,
`python/bin/python3` and `venv/bin/python` with the runtime server module in `core/` beside the
runtime, `runtime/airflow/`, the runtime root or the legacy `che/` directory. A usable
installation takes precedence over environment overrides.

When no usable installation exists, production lookup uses both absolute `AIRFLOW_CORE_DIR` and
`AIRFLOW_CORE_PYTHON` and runs the interpreter with `-m runtime.server` in `AIRFLOW_CORE_DIR`.
`AIRFLOW_*` names take precedence over legacy `CHE_*` aliases. To run the production client
against a checkout, export both paths from `clients/macos`:

```sh
export AIRFLOW_CORE_DIR="$(cd ../.. && pwd)"
export AIRFLOW_CORE_PYTHON="$AIRFLOW_CORE_DIR/.venv/bin/python"
swift run Airflow
```

This still prefers an installed runtime. Use the development launcher to ignore installed runtimes.

## Development launcher

From the repository root:

```sh
make app-plan
make dev-app
```

`make app-plan` runs `python3 tools/checks/dev_launch.py --dry-run`. It prints the build, sign and
launch commands, the checkout environment and any missing prerequisites without building, signing
or launching anything. `make dev-app` builds with
`sh clients/macos/scripts/build-app.sh --defer-signing --development` into
`clients/macos/build/development/Airflow.app` (bundle identifier `app.airflow.mac.dev`), signs it
ad hoc with `/usr/bin/codesign --force --sign -`, and runs the bundle executable directly with
`AIRFLOW_CORE_DIR` and `AIRFLOW_CORE_PYTHON` set to the checkout. It clears
`AIRFLOW_SETUP_URL` and `CHE_SETUP_URL` so setup downloads are disabled, and it installs nothing.

The development launcher needs `python3` on `PATH`, `.venv/bin/python` from `make setup`, the
runtime server module, and `clients/macos/scripts/build-app.sh`. The development client is compiled
with `AIRFLOW_DEVELOPMENT`, requires both checkout variables, and ignores any installed runtime.
