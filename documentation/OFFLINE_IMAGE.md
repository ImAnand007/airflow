# Offline disk image

The offline disk image is a local disk image whose first-run installer embeds a release payload.
It lets setup install the required runtime, core and model archives from the bundled payload
instead of downloading them; optional models in the payload stay waiting until selected. It is
built from local artifacts only, never from a public release. It needs no tag, release workflow,
GitHub release or published model release.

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
before the manifest command. `build_manifest.py --models models --local-models` archives the
folders of the models the release lists into the payload and records relative URLs, sizes and
SHA-256 digests. Any other folder under `models/` is left out and never read.

`--local-models` is opt-in and intended for a trusted offline build. It makes `build_manifest.py`
ignore `data/models.release.json` even when that file exists in the checkout and match the local
model archives in the folder instead, with relative archive names for every model item. The
runtime and core entries are still built from the folder, and the checkout, including
`data/models.release.json`, is left untouched. Required local models are the project models in
`data/models.lock.json`; optional public speech models are listed only when their archive is
present.

Without `--local-models`, `build_manifest.py` keeps the normal release behavior. If
`data/models.release.json` exists, it copies those published model entries verbatim, with their
absolute remote URLs, instead of matching local model entries. If that file does not exist, it
lists the local model archives in the folder. An offline payload needs relative URLs only, so
payload validation rejects a manifest with remote URLs. Do not edit tracked lock or release files
to work around that; pass `--local-models` for the offline payload.

The manifest step requires one `runtime-*.tar.xz` and the single `core-<release>.tar.xz`. With
local model matching, it matches each model to exactly one archive named `<slug>.tar.xz` or
`<slug>-<digest>.tar.xz`, where `<digest>` has at least eight hexadecimal characters; two matching
archives are refused with both names in the error, while overlapping slugs such as `selector` and
`selector-extra` stay apart. Packing a model writes `<slug>-<first eight hex digits of its
SHA-256>.tar.xz` and leaves any older archive in place, so remove a stale archive before rebuilding
the manifest for that model. A required model with no archive fails the manifest step; an optional
model with no archive is left out.

### Rebuilding from another commit

The model archives do not change with the code, so a rebuild can keep them. Remove the older
runtime archive when `build_runtime.py --key` prints a different key, build the runtime and the core
again, and write the manifest without `--models`, which lists the archives already in the folder.
With `UV_OFFLINE=1` every `uv` step uses the local cache or fails, and nothing is downloaded.

```sh
.venv/bin/python tools/packaging/build_manifest.py \
    --folder "$PAYLOAD" --release "$RELEASE" --local-models
```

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
regular file of at most 1 MiB with version 1, the release being built, exactly the fields each
archive item needs (including nonempty Spanish and English titles, a positive Int64 byte count and
a 64-character hexadecimal SHA-256), and relative flat `.tar.xz` names. It must list exactly the
required `runtime`, `core`, `models/selector`, `models/prefilter` and `models/stt` archives; ids
must equal destinations, extra destinations must be optional model paths under `models/`, and
ids, destinations and archive names must be unique (compared case-insensitively). Every declared
archive must be a regular file whose compressed bytes match the manifest size and SHA-256, and
the size and digest are checked again while staging.

Each archive must also stay within 100000 entries and 4 GiB uncompressed, use safe relative paths
of at most 1024 bytes with components of at most 255 bytes, and reject duplicates, casefold or
Unicode normalization collisions, hard links, devices, special entries, setuid or setgid
permissions and non-null trailing data. Symlinks are allowed only in the runtime archive and must
target a regular sibling basename in the same directory. Required members are an executable
nonempty `bin/python3` in the runtime (as a regular file or a symlink to an executable regular
sibling), nonempty regular `runtime/server.py`, `VERSION` and `data/models.lock.json` in the
core, and nonempty regular `config.json` and `model.safetensors` in `models/selector` and
`models/prefilter`; `models/stt` also requires `packed.json`. The core `VERSION` must be at most
1024 bytes, and its content with trailing CR and LF bytes removed must equal the release being
built. Optional model archives must contain at least one nonempty regular file. The dry-run plan
validates the payload and prints commands without writing a disk image.

`stage_payload` copies only `manifest.json` and the declared archives into a fresh staging
directory, sets the directory to mode `0755` and those files to `0644` before renaming it into
place, leaves the source payload and its permissions unchanged, and refuses an existing
destination. After staging, the offline builder writes `sizes.json` beside the embedded
`manifest.json` (never in the source `PAYLOAD`), a compact sorted JSON object mapping each declared
destination to the uncompressed byte total of its validated archive entries. It is created
exclusively with mode `0644`; an existing file is refused, and no file is written when staging
returns no sizes.

Setup treats `sizes.json` as optional for a bundled payload: a missing file keeps older payloads
compatible and preflight reserves compressed bytes only. When present, it must be a regular
non-symlink file of at most 1 MiB containing only plain JSON punctuation, whitespace, duplicate-free
keys without escapes, and integers without leading zeros: exactly one positive integer entry per
manifest destination, each at most 4 GiB. Malformed content fails with a manifest issue. Before
installing the required items and before installing selected optional items, setup checks available
capacity for important usage on the installation volume. For each pending item it reserves the
manifest's compressed bytes plus, when `sizes.json` lists the destination, that uncompressed size,
saturating sums at the signed 64-bit maximum. Unselected optional items wait and are not counted.
If capacity is short, setup fails with a space issue reporting the shortfall.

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

### Offline disk image check

The offline setup check is opt-in and runs against a locally built offline disk image. Export
`IMAGE` with the path of a trusted local image, then run the target:

```sh
export IMAGE=/absolute/path/to/Freefall-0.2.0-offline.dmg
make verify-offline-dmg
```

`IMAGE` must name an existing nonempty regular `.dmg` file, not a symlink; relative paths and `~`
are resolved when read. The target verifies the image with `hdiutil verify`, mounts it read-only
with `-readonly -nobrowse -noautoopen`, checks the mounted `Freefall.app` with `codesign --verify
--strict`, compiles the checkout's `Setup` sources and `tools/checks/VerifyOfflineSetup.swift` with
`swiftc` for `arm64-apple-macos14.0`, and runs the harness against the mounted app. It requires an
Apple Silicon Mac with macOS 14 or later. It transfers no data over the network and does not launch
`Freefall.app` or show any app or GUI. `python3 tools/checks/verify_offline_dmg.py --dry-run` with
`IMAGE` exported prints the planned commands and environment without mounting the image or
creating a workspace.

The outer check creates a private `freefall-verify-offline-<random>` workspace (mode `0700`) under
the system temporary directory with `mount`, `home`, `tmp` and `module-cache` subdirectories (each
mode `0700`). The harness creates its own `freefall-offline-verify-<UUID>` installation root (mode
`0700`) under the workspace `tmp` directory, which is its `TMPDIR`; it runs with `HOME` inside the
workspace and sets `FREEFALL_CLOUD=0`, `FREEFALL_MODELS_OFFLINE=1` and `HF_HUB_OFFLINE=1`.

Before installing, setup checks available capacity for important usage on the installation volume
for the pending required items: their compressed manifest bytes plus, when `sizes.json` lists the
destination, their declared uncompressed bytes, with saturating sums at the signed 64-bit maximum.
Optional models stay waiting and are not counted. The first, cold pass installs the required
payload items into the temporary root; setup validates the installed layout, including nonempty
`core/VERSION`, `core/data/models.lock.json`, `core/runtime/server.py`, the runtime interpreter
and the model files. The second pass checks that the installed receipt and layout are reused
without reinstalling: the required destination directories and `installed.json` keep their device,
inode and file type.

The harness requires `sizes.json` for this check: a missing or invalid file fails with
`verification failed: payload_sizes`. After the cold pass it checks each required destination's
installed regular-file bytes (excluding symlinks) against its declared uncompressed size, failing
with `installed_sizes` on a mismatch. It then checks the installed `core/VERSION`, which must be a
regular file of at most 1024 bytes whose content, with surrounding CR and LF trimmed, equals the
release from `Info.plist`, failing with `core_version` otherwise. On success the harness prints
four decimal metric lines: `cold_pass_milliseconds`, `second_pass_milliseconds`, `total_bytes`
(sum of the required items' manifest compressed bytes, the only selected items) and
`installed_bytes` (regular-file bytes under the installation root after the cold pass, including
`installed.json` and excluding symlinks and directories). The outer check prints those four
sanitized metric lines, each name once with 1 to 19 digits, followed by `verified offline image:
<image>`.

On success the harness removes its installation root and the outer check detaches and removes the
workspace. On failure the harness attempts to remove its installation root and prints
`verification failed: <code>` with a non-zero exit status. The outer check tries to detach and
remove the workspace, keeping it with a reported error when detach fails or the mountpoint is
still mounted; its own failures print `verify-offline-dmg: <problem>`.

The check reads the mounted app's `Info.plist`, payload and code signature, and the checkout's
Swift setup sources and harness. It never launches `Freefall.app` or executes the installed
runtime or model programs, although `Setup` uses `/usr/bin/tar` to unpack archives. Signature
checks verify the mounted bundle's code signature only; they do not require a Developer ID
signature, check an identity or Apple team, or verify notarization or Gatekeeper acceptance. The
check is an integrity and setup-reuse check, not a security boundary: it verifies the bundle
marker, release, required items, sizes, SHA-256 digests, extraction, installed layout and core
version, but it does not authenticate the manifest or isolate the network. A tampered bundle with
a matching manifest is inside its trust boundary.

### Offline setup smoke check

On an Apple Silicon Mac with macOS 14 or later, without a disk image, run from the repository root:

```sh
python3 -m tools.checks.smoke_offline_setup
```

It compiles the checkout's `clients/macos/Sources/FreefallSetup` sources and
`tools/checks/VerifyOfflineSetup.swift`, builds three synthetic app fixtures in isolated temporary
workspaces, and runs the compiled harness against each: a valid fixture must print all four
metrics, a fixture whose `core/VERSION` does not match the release must fail with
`verification failed: core_version`, and a fixture whose `sizes.json` declares each uncompressed
size one byte too large must fail with `verification failed: installed_sizes`. It prints the valid
fixture's four metric lines and `offline setup smoke passed` on success, or
`smoke-offline-setup: <problem>` on failure. It needs no disk image, network access or app launch.
The `swift` workflow runs it once, in the `production-release` matrix mode after the release
executable build, from the repository root.
