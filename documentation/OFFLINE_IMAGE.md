# Offline disk image

The offline disk image is a local disk image whose first-run installer embeds a release payload.
It lets a Mac install Freefall without downloading the runtime, core or model archives during
setup. It is built from local artifacts only, never from a public release.

## Requirements

`PAYLOAD` must be exported in the environment and be non-empty. There is no default. The payload
is a folder of trusted local artifacts with relative URLs only.

```sh
export PAYLOAD="$PWD/dist/offline-0.2.0"
```

The payload must hold the runtime archive, the core archive, the `selector`, `prefilter` and `stt`
model archives, and `manifest.json`. `make offline-dmg-plan` runs the builder in dry-run mode: it
validates those embedded local archive inputs and prints the planned commands without building,
signing or overwriting anything. `make offline-dmg` builds the image only when
`dist/Freefall-<release>-offline.dmg` does not already exist; an existing image is never
overwritten.

## Preparing the payload

Prepare the runtime, core and model packs in advance. Building the runtime needs the standalone
Python and locked packages, and provisioning the model packs needs the local weights. Those
prerequisites can require network access when they are built or downloaded; they are separate
from the embedded first-run installer.

The payload is assembled with the existing packaging commands. Replace `0.2.0` with the release
string from `pyproject.toml`.

```sh
export PAYLOAD="$PWD/dist/offline-0.2.0"
export RELEASE=0.2.0

mkdir -p "$PAYLOAD"

.venv/bin/python tools/packaging/build_runtime.py --out "$PAYLOAD"

.venv/bin/python tools/packaging/build_core.py \
    --out "$PAYLOAD" --release "$RELEASE" --runtime "$PAYLOAD/runtime"

.venv/bin/python tools/packaging/build_manifest.py \
    --folder "$PAYLOAD" --release "$RELEASE" --models models
```

Place the trusted `models/selector`, `models/prefilter` and `models/stt` folders under `models/`
before the manifest command. `build_manifest.py --models models` archives every model folder into
the payload and records relative URLs, sizes and SHA-256 digests.

If `data/models.release.json` exists in the checkout, `build_manifest.py` copies its absolute
remote model URLs instead of the local model entries. An offline payload needs relative URLs only,
so such a manifest is rejected by the plan step. Do not edit tracked lock or release files to work
around that.

## Building and limits

```sh
make offline-dmg-plan
make offline-dmg
```

The plan target uses `.venv/bin/python` with `--dry-run`; the build target uses
`uv run --locked --group release` and matches `make dmg`. Both read `VERSION` from `pyproject.toml`
and quote the exported `PAYLOAD` in the shell.

Both targets trust the payload folder selected by `PAYLOAD` as local input and do not fetch remote
artifacts. Validation checks integrity and shape, not authenticity: `manifest.json` must be a
regular file of at most 1 MiB with relative flat `.tar.xz` names and the required `runtime`,
`core`, `models/selector`, `models/prefilter` and `models/stt` archives. Every declared archive
must be a regular file whose compressed bytes match the manifest size and SHA-256, and the digest
is checked again while staging. Each archive must also stay within 100000 entries and 4 GiB
uncompressed, use safe relative paths and bounded symlinks, and include the required core paths.
The dry-run plan validates the payload and prints commands without writing a disk image.

The offline builder produces a fresh `dist/Freefall-<release>-offline.dmg` only. It ad hoc signs
the app it embeds and uses no signing identity. It is never signed or notarized as a distribution
build; it does not replace the release workflow or its Developer ID signed image.

The embedded installer only removes the payload download from setup, so setup itself uses the
bundled payload offline. After setup Freefall keeps its normal behavior: the offline image does not
disable cloud planning, model hub access or other network features, and it is not an offline
runtime switch or sandbox.

## Optional verification

The offline setup check can be compiled locally with Swift and run against the mounted offline app.
It requires an Apple Silicon Mac with macOS 14 or later and at least 2 GB of free space on the
volume holding the system temporary directory; larger payloads need proportionally more space.

```sh
swiftc -swift-version 6 -parse-as-library -package-name Freefall \
    -target arm64-apple-macos14.0 \
    clients/macos/Sources/FreefallSetup/*.swift tools/checks/VerifyOfflineSetup.swift \
    -o dist/verify-offline-setup

dist/verify-offline-setup /Volumes/Freefall/Freefall.app
```

Pass the path to the locally built `Freefall.app` from a mounted read-only offline image. The check
creates a private `freefall-offline-verify-<UUID>` directory (mode `0700`) under the system
temporary directory and runs `Setup` twice against that installation root. The first, cold pass
installs the required payload items into the temporary directory; optional models stay waiting.
The second pass checks that the installed receipt and layout are reused without reinstalling. On
success it prints `cold_pass_milliseconds`, `second_pass_milliseconds`, `total_bytes` (declared
bytes of the required items) and `installed_bytes` (regular-file bytes installed after the first
pass, excluding symlinks), then removes the temporary directory. On failure it attempts cleanup and
prints `verification failed: <code>` with a non-zero exit status.

The check reads `Info.plist` and the bundled payload only. It never launches `Freefall.app` or
executes the installed runtime or model programs, although `Setup` uses `/usr/bin/tar` to unpack
archives. It is an integrity and setup-reuse check, not a security boundary: it verifies the bundle
marker, release, required items, sizes, SHA-256 digests, extraction and installed layout, but it
does not authenticate the manifest, verify code signatures or notarization, or isolate the network.
A tampered bundle with a matching manifest is inside its trust boundary.
