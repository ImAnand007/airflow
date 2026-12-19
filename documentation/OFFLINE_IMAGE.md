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

The offline builder produces a fresh `dist/Freefall-<release>-offline.dmg` only. It ad hoc signs
the app it embeds and uses no signing identity. It is never signed or notarized as a distribution
build; it does not replace the release workflow or its Developer ID signed image.

The embedded installer only removes the payload download from setup. After setup Freefall keeps
its normal behavior: the offline image does not disable cloud planning, model hub access or other
network features, and it is not an offline runtime switch or sandbox.
