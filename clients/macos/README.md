# Freefall for macOS

A menu bar client for macOS 14 or later. It starts the Python core as a child and exchanges
UTF-8 JSON lines over pipes. Listening, execution and safety decisions belong to the core.

- `FreefallProtocol` validates records and frames incoming bytes before decoding.
- `FreefallCore` locates the runtime, owns the pipes and publishes session snapshots.
- `FreefallSetup` verifies downloads, installs releases and reports progress without AppKit.
- `FreefallUI` renders localized menu, practice, settings and bubble views from session snapshots.
- `Freefall` renders those values with AppKit and SwiftUI and sends user choices back.
- `FreefallSnapshots` renders the same views without starting the app, core or downloads.

The click-through overlay shows rings, circles, boxes, underlines, highlights, arrows and text
beside controls. Notes appear beside a control or stack above the transcript on the main screen.
Each mark and note expires independently: `ms` overrides the default of six seconds for drawings
and five for notes. The client keeps the newest 24 marks and four notes, fades them out on
`clear`, and schedules no overlay refresh when nothing is pending.

## First launch

Freefall opens the six-step guide on first launch. Grant Microphone and Accessibility access,
then practice with the on-screen key, Space or right Option. Press Escape twice to stop.
Practice uses simulated pages and local responses. Reopening **How to use** stops the listener
before the window appears. Closing with Command-W restores the previous listening mode.

The bottom strip shows overall progress and estimated time left. Pause and
resume there, or retry after reconnecting or freeing space. Closing the window keeps downloads
running. Choose **Start** at the end of the guide to start listening once the core is ready.
The cloud opens a panel with the last command, current steps and settings shortcuts.
Choose **Settings > Models** to fetch optional downloads or check for updates. The profile
editor saves flat fields in `~/Library/Application Support/Freefall/me.yaml`, preserving other
keys, and asks the core to read it again (`profile_reload`).

## Releases

Set the `FreefallSetupURL` string in the app's Info.plist to a trusted HTTPS folder containing
`manifest.json`, or set `FREEFALL_SETUP_URL` in the environment to override it. With neither set,
the client skips setup downloads and starts the installed runtime or checkout directly.

The manifest supplies relative URLs and SHA-256 digests. Under `~/Library/Application Support/Freefall`,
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
FREEFALL_SETUP_URL=http://127.0.0.1:8000/ swift run Freefall
```

Plain HTTP is limited to loopback. If the server ignores a range, the download starts over.

## Build and test

From `clients/macos` with a Swift 6 toolchain:

```sh
swift build
swift test
swift run FreefallSnapshots
```

The gallery writes 2x PNGs into `build/snapshots/`. The static renderer uses a neutral desk
behind the glass, settled words and a stationary aura. The live client uses the system
ultra-thin material, a white tint in light mode and charcoal with light text in dark mode.
The design tests pin a portable subset of the artboard measurements and shared CSS values;
they do not need the original design directory.

Tests run without a screen or the Python runtime. They use an in-memory peer and a small shell
child. Update the [protocol](../../documentation/PROTOCOL.md) and
[shared examples](../../protocol/fixtures/messages.json) together. Tests read those examples
directly, including the handshake used by the shell child.

## Run against a checkout

From `clients/macos`, with the core environment installed at the repository root:

```sh
export FREEFALL_CORE_DIR="$(cd ../.. && pwd)"
export FREEFALL_CORE_PYTHON="$FREEFALL_CORE_DIR/.venv/bin/python"
swift run Freefall
```

Both paths must be absolute. The client runs the interpreter with `-m runtime.server` in
`FREEFALL_CORE_DIR` when there is no installed runtime. Under `~/Library/Application Support/Freefall/runtime`
it checks `bin/python3`, `python/bin/python3` and `venv/bin/python` with the core in `freefall/`,
the runtime root or the legacy code directory. The old installation and environment names
are fallbacks during migration. `FREEFALL_*` overrides take precedence.

Run `scripts/build-app.sh` to assemble and ad hoc sign `build/Freefall.app`. The bundle contains
the client only and uses the same runtime lookup.
