# Offline disk image

The offline disk image is a local disk image whose first-run installer embeds a release payload.
It lets setup install the required runtime, core and model archives from the bundled payload
instead of downloading them; optional models in the payload stay waiting until selected. It is
built from local artifacts only, never from a public release.

## Requirements

`PAYLOAD` must be exported in the environment and be non-empty. There is no default. The payload
is a folder of trusted local artifacts with relative URLs only.

```sh
export PAYLOAD="$PWD/dist/offline-0.2.0"
```

The payload must hold the runtime archive, the core archive, the `selector`, `prefilter` and `stt`
model archives, and `manifest.json`; any extra model archives must be optional.
`make offline-dmg-plan` runs the builder in dry-run mode: it validates those embedded local archive
inputs and prints the planned commands without building, signing or overwriting anything.
`make offline-dmg` builds the image only when
`dist/Freefall-<release>-offline.dmg` does not already exist; an existing image is never
overwritten.

## Preparing the payload

Prepare the runtime, core and model packs in advance. Building the runtime needs a real CPython
3.12 managed by `uv`, separate from the Python version used by the development shell or `.venv`,
and the locked packages; provisioning the model packs needs the local weights.
`tools/packaging/build_runtime.py` resolves the managed interpreter with `uv python find 3.12`
(its default `--python 3.12`), copies it whole, and installs the locked packages into it; install
a managed Python 3.12 with `uv python install 3.12` if needed. Those prerequisites can require
network access when they are built or downloaded; they are separate from the embedded first-run
installer.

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
    --folder "$PAYLOAD" --release "$RELEASE" --models models --local-models
```

Place the trusted `models/selector`, `models/prefilter` and `models/stt` folders under `models/`
before the manifest command. `build_manifest.py --models models --local-models` archives every
model folder into the payload and records relative URLs, sizes and SHA-256 digests.

`--local-models` is opt-in and intended for a trusted offline build. It makes `build_manifest.py`
ignore `data/models.release.json` even when that file exists in the checkout, match the local
model archives instead, and write relative archive names. It leaves the checkout, including
`data/models.release.json`, untouched.

Without `--local-models`, `build_manifest.py` keeps the normal release behavior. If
`data/models.release.json` exists, it copies those published model entries verbatim, with their
absolute remote URLs, instead of matching local model entries. An offline payload needs relative
URLs only, so the plan step rejects a manifest with remote URLs. Do not edit tracked lock or
release files to work around that; pass `--local-models` for the offline payload.

The manifest step requires one `runtime-*.tar.xz` and the single `core-<release>.tar.xz`. With
local model matching, it matches each model to exactly one archive named `<slug>.tar.xz` or
`<slug>-<digest>.tar.xz`, where `<digest>` has at least eight hexadecimal characters; two matching
archives are refused with both names in the error, while overlapping slugs such as `selector` and
`selector-extra` stay apart. Packing a model writes `<slug>-<first eight hex digits of its
SHA-256>.tar.xz` and leaves any older archive in place, so remove a stale archive before rebuilding
the manifest for that model. A required model with no archive fails the manifest step; an optional
model with no archive is left out.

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
regular file of at most 1 MiB with relative flat `.tar.xz` names and exactly the required
`runtime`, `core`, `models/selector`, `models/prefilter` and `models/stt` archives; extra model
destinations must be optional. Ids, destinations and archive names must be unique (compared
case-insensitively). Every declared archive must be a regular file whose compressed bytes match
the manifest size and SHA-256, and the digest is checked again while staging. Each archive must
also stay within 100000 entries and 4 GiB uncompressed, use safe relative paths, allow symlinks
only in the runtime archive and only to a regular sibling, reject setuid or setgid entries, and
include the required nonempty files and an executable runtime interpreter. The dry-run plan
validates the payload and prints commands without writing a disk image.

`stage_payload` copies only `manifest.json` and the declared archives into a fresh staging
directory, sets the directory to mode `0755` and those files to `0644` before renaming it into
place, leaves the source payload and its permissions unchanged, and refuses an existing
destination. After staging, the offline builder writes `sizes.json` beside the embedded
`manifest.json` (never in the source `PAYLOAD`), a compact sorted JSON object mapping each declared
destination to its validated uncompressed byte total. It is created exclusively with mode `0644`;
an existing file is refused, and no file is written when staging returns no sizes.

Setup treats `sizes.json` as optional: a missing file keeps older payloads compatible and preflight
reserves compressed bytes only. When present, it must be a regular non-symlink file of at most
1 MiB with exactly one positive integer entry per manifest destination, each at most 4 GiB;
malformed content fails with a manifest issue. Before installing the required items and before
installing selected optional items, setup checks available capacity for important usage on the
installation volume. For each pending item it reserves the manifest's compressed bytes plus, when
`sizes.json` lists the destination, that uncompressed size, saturating sums at the signed 64-bit
maximum. Unselected optional items wait and are not counted. If capacity is short, setup fails
with a space issue reporting the shortfall.

The offline builder produces a fresh `dist/Freefall-<release>-offline.dmg` only. It ad hoc signs
the app it embeds and uses no signing identity. It is never signed or notarized as a distribution
build; it does not replace the release workflow or its Developer ID signed image.

The embedded installer only removes the payload download from setup, so setup itself uses the
bundled payload offline. Launching the app from a bundled payload sets
`FREEFALL_MODELS_OFFLINE=1`, `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1` and
`HF_HUB_DISABLE_TELEMETRY=1` on the Python child process. Missing required project packs then fail
closed instead of being fetched, libraries that honor the Hugging Face offline variables do not
download models, and Hugging Face Hub telemetry is disabled.

That launch environment does not set `FREEFALL_CLOUD=0`, so it does not disable the opt-in cloud
planner or ordinary network actions. Cloud planning stays off until the user enables it. To keep
planning local, choose **Only on this Mac** in **Settings > Intelligence** (saved as `"cloud":
false`), or start the core with `FREEFALL_CLOUD=0`, which forces local planning for one run even
after consent is saved. Looking is off by default and needs explicit consent; leave **Look at the
screen when it has to** off in **Settings > General**, or set `FREEFALL_LOOK=0`, to prevent screen
pictures from being sent when cloud planning is enabled. These controls do not isolate the
network: the offline image is not an offline runtime switch or sandbox, and opening a browser or
app can still use the network. For a checkout run, `tools/checks/dev_launch.py --offline` also sets
`FREEFALL_CLOUD=0` on its child, but it is still not process network isolation.

The optional pointer model is not part of the offline DMG. Its runtime archive excludes `torch`,
and the pointer model (default `inclusionAI/UI-Venus-1.5-2B`, or `Hcompany/Holo-3.1-0.8B` when
selected) loads only from local files with `local_files_only=True` and is never downloaded at
locate time. Pointing at an unnamed icon stands down when the pointer or `torch` is absent, while
reading window text with macOS Vision is unchanged.

## Optional verification

The offline setup check is opt-in and runs against a locally built offline disk image:

```sh
make verify-offline-dmg IMAGE=/absolute/path/to/Freefall-0.2.0-offline.dmg
```

`IMAGE` must be an absolute path to a locally built image from a trusted source. The target checks
the image checksum, mounts it read-only, compiles the current source `Setup` verification harness
and runs it against the mounted `Freefall.app`. It requires an Apple Silicon Mac with macOS 14 or
later. It transfers no data over the network and does not launch `Freefall.app` or show any app or
GUI.

The check also needs enough available capacity for important usage on the volume holding the system
temporary directory for the required items: their compressed bytes plus, when `sizes.json` is
present, their declared uncompressed bytes. Optional models stay waiting and are not counted.

The check creates a private `freefall-offline-verify-<UUID>` directory (mode `0700`) under the system
temporary directory and runs `Setup` twice against that installation root. The first, cold pass
installs the required payload items into the temporary directory; optional models stay waiting.
The second pass checks that the installed receipt and layout are reused without reinstalling. On
success it prints `cold_pass_milliseconds`, `second_pass_milliseconds`, `total_bytes` (sum of the
required items' manifest compressed bytes) and `installed_bytes` (regular-file bytes installed
after the first pass, excluding symlinks), then removes the temporary directory. On failure it
attempts cleanup and prints `verification failed: <code>` with a non-zero exit status.

The check reads `Info.plist` and the bundled payload only. It never launches `Freefall.app` or
executes the installed runtime or model programs, although `Setup` uses `/usr/bin/tar` to unpack
archives. Signature checks cover only the local ad-hoc signature; they do not verify a Developer ID
signature, notarization or Gatekeeper acceptance. The check is an integrity and setup-reuse check,
not a security boundary: it verifies the bundle marker, release, required items, sizes, SHA-256
digests, extraction and installed layout, but it does not authenticate the manifest or isolate the
network. A tampered bundle with a matching manifest is inside its trust boundary.
