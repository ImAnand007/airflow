# Releasing Airflow

A release is built by the GitHub Actions workflow `.github/workflows/release.yml` in `galfrevn/airflow`.
It turns a clean checkout into the runtime archive, the core archive, `manifest.json`,
`SHA256SUMS` and a signed, notarized disk image. The workflow only creates a GitHub draft release;
it never publishes it or marks it latest, and publishing the draft is a manual action by the owner.
Model packs are published separately by the owner (see [The models](#the-models)), and `preflight`
blocks the workflow until they are published and listed in `data/models.release.json`.

Packaging runs on an Apple silicon Mac with [uv](https://docs.astral.sh/uv/) and the Xcode command
line tools, and never opens an app or a window. `X` below is the release string carried by
`pyproject.toml` (0.2.0 today); `--release` overrides it. The local commands below use `python`;
the workflow prepares isolated tool environments from `uv.lock` with
`tools/packaging/locked_tools.py` and runs each packaging step from its own interpreter (see
[Pinned release tooling](#pinned-release-tooling)).

The workflow runs on a pushed tag `v<version>` or on a manual `workflow_dispatch` with a version
input. Before creating a draft, it runs these jobs:

- `version` validates the event and version with `python3 tools/packaging/version.py`. A pushed
  tag must be a `v<version>` tag. A manual release must run on `main` or on the matching
  `v<version>` tag; the input must be a single-line version whose base (major, minor, patch)
  matches `pyproject.toml`. Either form accepts safe pre-release and build suffixes. A manual run
  does not push a tag. A second step runs `python3 tools/packaging/version.py --guard` with
  `GH_TOKEN`, `GITHUB_REPOSITORY` and the exact event identity. The guard requires the tag
  `v<version>` to exist and point at the exact workflow commit (`GITHUB_SHA`), and refuses a
  version whose GitHub release already exists, draft or published, including for a manual run on
  `main`. A pushed tag at the exact commit is accepted. Annotated tags are resolved through their
  tag objects (up to four levels) to their commit; missing, malformed or unavailable GitHub
  metadata fails closed.
- `python`, `swift` and `quality` call the reusable workflows `python.yml`, `swift.yml` and
  `quality.yml`, the same checks CI runs: the full Python suite on Linux (Python 3.12 and 3.13) and
  macOS (Python 3.12), the portable Python logic subset on Windows (Python 3.12), the Swift tests
  (`swift test --parallel`) and release build, and ruff, actionlint, link checks, Python
  compilation and shell syntax; the whitespace check runs on pull requests. The reusable workflows
  declare `permissions: contents: read` and receive no secrets.
- `preflight` depends on `version` and the three checks. It prepares its tools from `uv.lock` with
  `locked_tools.py` and refuses the whole workflow when one of the five signing secrets below is
  missing, or when a required model pack is missing or not published. It receives only presence
  flags for the secrets, not their values, plus a read-only `GH_TOKEN` for the publication check.
- `engine` prepares its runtime tools from `uv.lock`, restores or builds and caches the unsigned
  runtime, signs and archives it, unpacks the signed archive to check the core against it, and
  uploads the runtime and core archives. It receives only the certificate and its password. A
  final `if: always()` step deletes the temporary keychain and any decoded secret files.
- `app` prepares its disk image tools from `uv.lock`, restores the Swift build cache, builds,
  signs and notarizes the disk image, checks the signature and staple with
  `xcrun stapler validate`, and uploads the disk image. It receives all five secrets and records
  the signing identity for `verify`. A final `if: always()` step deletes the temporary keychain
  and any decoded secret files.
- `verify` prepares its manifest tools from `uv.lock`, downloads the engine and app artifacts,
  writes `manifest.json` and `SHA256SUMS` (`shasum -a 256` over the disk image, runtime archive,
  core archive and manifest), and runs `verification.py --require-signed` with the identity
  recorded by `app`. It refuses to let the draft be created unless the disk image is signed by
  the expected Developer ID identity and Apple team, notarized, accepted by Gatekeeper and
  unaltered, every Mach-O binary in the runtime archive is signed by the same identity and team
  and the app and main runtime interpreter carry their required hardened runtime and
  entitlements, and the manifest and checksums match the archives byte for byte. Remote model
  URLs are validated for HTTPS syntax and not fetched. It uploads the checked release folder.
- `draft` is the only job with write permission. Immediately before creating the release it runs
  the release guard again with the same event identity, so a tag or release that changed during
  the build is refused. It creates the GitHub release `v<version>` as a draft with
  `--draft --verify-tag --target "$GITHUB_SHA"` and `--generate-notes`; `--verify-tag` makes the
  command fail if the tag does not exist, so the draft never creates a tag implicitly. The draft
  points at the exact workflow commit and attaches the disk image, runtime, core, manifest and
  checksums. An existing release is never overwritten. The owner publishes the draft after
  review; the workflow never publishes it or marks it latest.

Permissions are read-only by default: the workflow sets `permissions: contents: read`, and the
`version`, `preflight`, `engine`, `app` and `verify` jobs and the reusable `python`, `swift` and
`quality` workflows have read-only contents access. `draft` is the only job with
`contents: write`. Checkout steps use `persist-credentials: false`. The signing secrets reach only
`engine` (the certificate and its password) and `app` (all five); `preflight` receives only
presence flags, `verify` receives only the identity string recorded by `app`, and `draft` receives
no signing secrets. `version` and `preflight` use a read-only `GH_TOKEN`; `draft` uses its
`contents: write` token to create the draft.

To try a build without secrets, use `build_dmg.py --dry-run`, `make dmg-plan` or run the commands
below in a scratch folder; never the release workflow.

## Why there are two archives

The runtime holds what changes when a dependency changes: the standalone CPython that `uv python`
knows, the packages `pyproject.toml` names and the Mach-O files that are signed. The core holds
what changes with every release: the project's packages, the data they read and `VERSION`.

They are separate so that a one-line fix rebuilds and re-downloads the small core instead of the
whole interpreter. The runtime is cached by its build key, twelve lowercase hex characters over
`uv.lock`, the exact Python patch version and the SHA-256 of the standalone interpreter executable,
the uv version, the canonicalized excluded package names, the runtime packaging scripts and
`runtime.entitlements`, the product import list, the export, prune and install flags,
`MACOSX_DEPLOYMENT_TARGET=14.0` and the `macos-arm64` architecture. The signing identity is not part
of the key, so an unsigned prepared tree can be signed later. The same inputs always give the same
key and the same archive name. The core is named after the release, because a release always
changes it.

In the workflow's `engine` job, `--key` names the cache entry `runtime-<key>-unsigned`, which holds
`dist/runtime`. `actions/cache/restore` restores that path under that key. On a miss,
`build_runtime.py --out dist --prepare` creates the unsigned folder and `actions/cache/save` saves
it under the same key; a hit skips both. Every run then runs
`build_runtime.py --out dist --package`, which signs the prepared folder and writes the archive.
The job unpacks that signed archive into `dist/runtime` and passes it to
`build_core.py --runtime dist/runtime`. The `app` job restores `clients/macos/.build` with a key
built from `swift-release`, the runner OS and architecture, a hash of `Package.swift` and
`Package.resolved`, and a hash of `Sources/**`, plus a prefix restore key, so an unchanged Swift
build is reused. `setup-uv` caching is enabled in `engine` and `app` with `uv.lock` as the
dependency glob.

## The five commands

**1. The runtime key.** Prints the key and builds nothing. The workflow uses it to name the cache.

```sh
python tools/packaging/build_runtime.py --key
```

It needs `packaging` and the standard library, not the project environment.

**2. The runtime.** Copies the standalone CPython, installs `pyproject.toml`'s dependencies into it
as hashed requirements, prunes what a user never runs, takes the folders of the building Mac out
(`birthplace.py`: a file that still names one stops the build), imports what the product needs, and
writes `DIR/runtime-<key>-macos-arm64.tar.xz`. The project's code and data are not copied into it:
they are the core.

```sh
nice -n 19 python tools/packaging/build_runtime.py --out DIR
```

Without a mode it builds the folder, signs every Mach-O file when `AIRFLOW_SIGN_IDENTITY` is set
(hardened runtime, timestamp and `runtime.entitlements`) and writes the archive. `--prepare` builds
the unsigned folder `DIR/runtime` and stops without signing or archiving. `--package` requires
`AIRFLOW_SIGN_IDENTITY` and a prepared `DIR/runtime`, signs it and writes the archive. `torch` is
left out by default (`release.py`: `RUNTIME_EXCLUDES`); `--without NAME` adds to that list, and a
package named there stays out even when another package requires it. `--python 3.13` builds against
another interpreter version. An archive build prints `archive`, `sha256` and `bytes` at the end;
`--prepare` prints the key, pruned count and import count instead.

**3. The core.** Copies the project's packages, the data they read at run time (only the folders
and files the core actually opens: `lang/`, `prompts/`, the YAML and JSON files) and `VERSION`,
then writes `DIR/core-X.tar.xz`. With `--runtime PATH` it asks the built core for `ready`, using
that runtime's interpreter and the core as the working directory, and fails the build when it does
not answer.

```sh
nice -n 19 python tools/packaging/build_core.py --out DIR --release X --runtime DIR/runtime
```

**4. The manifest.** Writes `DIR/manifest.json`: the runtime and the core first (both required),
then the models. A `url` is either relative to the manifest or absolute: the two archives and any
model archive built from a folder are relative, and a model the owner published to a GitHub
release is named by its absolute `https://github.com/...` address.

```sh
nice -n 19 python tools/packaging/build_manifest.py --folder DIR --release X
```

Models come from `data/models.release.json` when it exists (see below). Without it, the model
archives found in `DIR` are listed, and a model the app cannot start without that has no archive
fails the build. `--models FOLDER` archives every model folder under `FOLDER` into `DIR` first.

**5. The disk image.** Builds the Swift app with `clients/macos/scripts/build-app.sh`, which takes
the list of source files out of the program (`stripping.py`: a program that still names the folder of
the checkout stops the build), writes the release, the manifest address (`AirflowSetupURL`, the key the client reads) and the English and
Spanish usage strings into the app bundle, signs it with a hardened runtime, timestamp and
`app.entitlements`, draws the disk image window background with the cloud motif and makes
`DIR/Airflow-X.dmg` with `dmgbuild`. With a signing identity and notary profile, the build
submits a temporary ZIP of the app and staples the app before assembling the disk image. It then
signs, notarizes and staples the image.

```sh
AIRFLOW_SETUP_URL="https://<host>/airflow/0.2.0/" \
AIRFLOW_SIGN_IDENTITY="Developer ID Application: Your Name (ABCDE12345)" \
AIRFLOW_NOTARY_PROFILE=airflow-release \
nice -n 19 python tools/packaging/build_dmg.py --out DIR --release X
```

`--setup-url` also sets the address instead of `AIRFLOW_SETUP_URL`; the workflow passes it
explicitly. `--dry-run` prints every command and runs none. A notary profile requires a signing
identity. `AIRFLOW_SETUP_URL` points to the folder containing `manifest.json`. Local signing
settings are described under [Signing credentials and secrets](#signing-credentials-and-secrets).

### Local disk image builds with the Makefile

The Makefile provides an ad hoc local disk image setup that builds only the client image, not the
runtime, core, manifest or checksum list. It reads `VERSION` from `pyproject.toml` and defaults
`AIRFLOW_SETUP_URL` to `https://github.com/galfrevn/airflow/releases/download/v$(VERSION)`; set the
variable in the environment to point the app elsewhere.

- `make dmg-plan` unsets `AIRFLOW_SIGN_IDENTITY` and `AIRFLOW_NOTARY_PROFILE` and runs
  `.venv/bin/python tools/packaging/build_dmg.py --dry-run --release "$(VERSION)"`. It prints
  every command and runs none.
- `make dmg` runs `uv run --locked --group release python tools/packaging/build_dmg.py --release
  "$(VERSION)"` with the configured local signing options. Without credentials it produces an ad
  hoc signed app and an unsigned, unnotarized image.

Neither target replaces the release workflow. Use the five commands above to build the engine,
core and manifest for a complete local release folder.

For a local offline disk image with an embedded payload, export `PAYLOAD` and use
`make offline-dmg-plan` or `make offline-dmg`; see [OFFLINE_IMAGE.md](OFFLINE_IMAGE.md). Offline
images are local, ad hoc signed and need no tag, published model release or release workflow, and
they are never attached to a draft release.

## Pinned release tooling

The release workflow does not use the project environment for packaging. It pins uv to 0.13.10
through `astral-sh/setup-uv` (actions are pinned to commit SHAs) and prepares each tool
environment with `tools/packaging/locked_tools.py`, which reads `uv.lock`:

```sh
uv run --no-project --python 3.12 python tools/packaging/locked_tools.py \
    --environment <environment> --python 3.12 \
    --venv "$RUNNER_TEMP/airflow-tools/<environment>"
```

`locked_tools.py` resolves the requested packages and their dependencies from `uv.lock`, requires
every package to have a valid `sha256` hash, writes
`$RUNNER_TEMP/airflow-tools/<environment>.requirements.txt` with every matching `--hash`, creates
the virtual environment with `uv venv --python 3.12`, and installs with
`uv pip install --require-hashes --no-deps --only-binary :all:`. It refuses the project's `.venv`
and any Python version other than 3.12, and fails closed when a package or hash is missing or
malformed. The four environments are:

- `preflight`: `pyyaml`.
- `runtime`: `packaging` and `pyyaml`.
- `dmg`: `dmgbuild`, `ds-store`, `mac-alias`, `pillow` and `numpy`.
- `manifest`: `packaging` and `pyyaml`.

Each packaging script runs from its environment's interpreter
(`$RUNNER_TEMP/airflow-tools/<environment>/bin/python`). `verification.py` runs with
`uv run --no-project --python 3.12 python tools/packaging/verification.py` and needs only the
standard library. Quality checks pin ruff 0.17.8 and actionlint v1.7.12.

Local `make dmg` uses `uv run --locked --group release`, which takes `dmgbuild` from `uv.lock`.

## The models

The project's own models (`selector`, `prefilter`) and the packed speech model (`stt`) are packed
and uploaded once per set of models, by the owner, never by the workflow. Run `gh` authenticated
from a checkout of `galfrevn/airflow` (or otherwise make `gh repo view` name that repository); the
repository `publish_models.py` writes into the index comes from `gh repo view`, not from the
command:

```sh
nice -n 19 python tools/packaging/publish_models.py --tag models-v1 --dry-run
nice -n 19 python tools/packaging/publish_models.py --tag models-v1
```

It packs the models with `tools/scripts/pack_models.py`, makes one `<name>-<sha8>.tar.xz` each
(xz level 1 on every core: weights barely compress, so the level buys nothing), uploads them as
assets of the GitHub release `--tag` (creating it as a pre-release when it does not exist) and
writes `data/models.release.json` with the tag and the manifest item of every model, each with its
absolute download address
(`https://github.com/galfrevn/airflow/releases/download/<tag>/<file>`). Commit that file: the
workflow's `build_manifest.py` copies those items into the manifest as they are, so the release
folder holds no model archive at all. Model licenses and attribution are recorded in
[THIRD_PARTY.md](THIRD_PARTY.md). Model archives are `<slug>-<sha8>.tar.xz` files, never `.tgz`.

`--dry-run` still packs and hashes the models and runs `gh release view <tag>` to decide whether
the release already exists. It prints the planned `gh release create <tag> --prerelease` command
only when the release is missing, then one `gh release upload <tag> <archive>` per archive; it
does not run `gh repo view`, create or upload, and leaves `data/models.release.json` unchanged.

Before packaging, the `preflight` job requires `data/models.lock.json` to include `selector`,
`prefilter` and `stt`, and checks that `data/models.release.json` lists every required model
exactly once, with both titles, `kind: archive`, `required: true`, matching `id` and `unpack_to`
under `models/`, a positive integer `bytes`, a lowercase 64-character `sha256`, and a URL of the
exact form `https://github.com/<owner>/<repo>/releases/download/<tag>/<slug>-<sha8>.tar.xz`, where
`<slug>` is the model folder name and `<sha8>` is the first eight hex characters of that `sha256`;
`.tgz` and other archive names are rejected. In the workflow, with read-only `gh api` access, it
also checks that the repository is public (under the workflow's `GITHUB_REPOSITORY`, `galfrevn/airflow`)
and the tag is a published release (a pre-release is fine, a draft is not). Each uploaded asset
must be in the `uploaded` state, match its URL and byte count and carry the complete
`sha256:<digest>` metadata. That live metadata check only runs inside GitHub Actions:
`tools/packaging/publication.py` refuses `gh api` calls when `GITHUB_ACTIONS` is not `true`, and a
local run without the workflow environment reports that it could not verify the published release.
A missing or unreadable `data/models.release.json`, an unknown or extra entry, or stale assets
blocks the build. If the file or assets are stale, run
`python tools/packaging/publish_models.py --tag models-v2` with a fresh tag and commit the
generated file before tagging the app. Never fill in hashes by hand.

The public speech and vision models on Hugging Face are not part of `data/models.release.json` or a
release folder. `tools/scripts/setup_models.sh` can pre-fetch the public default speech,
per-language speech and configured pointer models; at runtime the default Parakeet model can be
downloaded on demand when the packed `models/stt` is absent, while optional second-hearing models
and the pointer model load only from the local Hugging Face cache (`local_files_only=True`).
`install_models.py` verifies the trained-pack index and `.tar.xz` archives described in
[SETUP.md](SETUP.md); its `--download` path runs
`gh release download <tag> --dir <tempdir> --pattern <archive>` from the repository checkout (no
`-R`), and its `--archives` path uses a local archive folder without `gh`. Neither path checks the
GitHub release metadata that `preflight` checks.

This checkout does not contain `data/models.release.json`, so `preflight` currently blocks the
release workflow and no draft can be created by this workflow until the owner publishes the model
packs and commits that file. The release disk image carries only the Swift client; first launch
needs a published release's `manifest.json`, runtime, core and every required model, all reachable
from the app's `AirflowSetupURL`. A local `make dmg` build or a draft release is not a standalone
installation. For a self-contained local image that embeds the payload, see
[OFFLINE_IMAGE.md](OFFLINE_IMAGE.md); it needs no published model release.

## Signing credentials and secrets

Local builds read signing settings from the checkout or the environment; the release workflow on
`galfrevn/airflow` reads five repository secrets. None of them is committed: `.secrets/` and `*.p12`,
`*.p8`, `*.key` and `*.pem` are gitignored.

Locally, `.secrets/airflow-signing-identity` holds only the 40-character fingerprint of one
`Developer ID Application` identity; the private key stays in the login Keychain. Use the
fingerprint from `security find-identity -v -p codesigning`. Both the standalone app script and
the disk image builder read this file. `AIRFLOW_SIGN_IDENTITY` takes precedence and accepts the
identity string used by `codesign` (the workflow uses the certificate common name).
`verification.py` does not read the `.secrets` file: for its signed checks, set
`AIRFLOW_SIGN_IDENTITY` to the certificate common name (`Developer ID Application: Your Name
(TEAMID)`), because it compares that string with the leaf `Authority` printed by `codesign -dvvv`
and requires the certificate's Team ID in parentheses to match `TeamIdentifier`.
`AIRFLOW_NOTARY_PROFILE` names a `notarytool` profile, normally `airflow-release`, created in
the local Keychain with `xcrun notarytool store-credentials airflow-release --key <path>
--key-id "$NOTARY_KEY_ID" --issuer "$NOTARY_ISSUER_ID"`. `AIRFLOW_KEYCHAIN` is optional locally;
when set, `build_dmg.py` passes `--keychain` to `notarytool submit` and to `codesign` for the disk
image. The workflow sets it to its temporary keychain; local builds leave it unset and use the
login Keychain. A malformed fingerprint or unavailable signing key stops the build. With no
identity configured, the app uses an ad hoc signature, runtime Mach-O files are left unsigned and
macOS may request permissions again after each rebuild. The disk image is signed when an identity
is configured; notarization also requires a notary profile.

The workflow stores no Apple ID password. Signing uses the `Developer ID Application` certificate
and its private key; notarization uses an App Store Connect API key (Key ID, Issuer ID and `.p8`).
The certificate common name carries the 10-character Apple Developer Team ID in parentheses, which
is the team `verify` checks against both the app and every runtime Mach-O binary.

Both signing jobs use the composite action `.github/actions/signing/action.yml` and clean up in a
final step that runs `if: always()`. The action decodes the certificate to
`$RUNNER_TEMP/certificate.p12` with `umask 077` and a trap that removes it on exit, creates a
temporary keychain at `$RUNNER_TEMP/release.keychain-db` with a random password, imports the
certificate with `security import ... -t cert -f pkcs12 -T /usr/bin/codesign -k "$keychain"`, sets
its partition list, and sets the user keychain search list to that keychain plus
`/Library/Keychains/System.keychain` and
`/System/Library/Keychains/SystemRootCertificates.keychain`. It sets `AIRFLOW_SIGN_IDENTITY` to
the first `Developer ID Application` common name reported by
`security find-identity -v -p codesigning "$keychain"` and exports `AIRFLOW_KEYCHAIN` to later
steps. The notary key is decoded to `$RUNNER_TEMP/notary.p8` with `umask 077` and a trap that
removes it on exit, and `xcrun notarytool store-credentials airflow-release --key "$notary_file"
--key-id "$NOTARY_KEY_ID" --issuer "$NOTARY_ISSUER_ID" --keychain "$keychain"` stores the profile
in the temporary keychain and sets `AIRFLOW_NOTARY_PROFILE=airflow-release`. The final cleanup
step in both `engine` and `app` runs even when the job fails: it resolves
`keychain="${AIRFLOW_KEYCHAIN:-$RUNNER_TEMP/release.keychain-db}"`, deletes the keychain with
`security delete-keychain "$keychain" || true` when it exists, and removes the keychain file,
`$RUNNER_TEMP/certificate.p12` and `$RUNNER_TEMP/notary.p8`.

Five secrets are required; `preflight` blocks the workflow when any is absent.

- **`MACOS_CERTIFICATE_P12_BASE64`**. In Keychain Access, export the `Developer ID Application`
  certificate *with its private key* as a `.p12` with a password, then
  `base64 -i DeveloperID.p12 | pbcopy`. The signing action decodes it to
  `$RUNNER_TEMP/certificate.p12` (removed on exit), imports it into the temporary keychain, and
  sets `AIRFLOW_SIGN_IDENTITY` and `AIRFLOW_KEYCHAIN` as described above.
- **`MACOS_CERTIFICATE_PASSWORD`**. The password chosen for that `.p12` export.
- **`NOTARY_KEY_ID`**. App Store Connect, Users and Access, Integrations, App Store Connect API:
  the ten-character Key ID of an API key with the Developer role.
- **`NOTARY_ISSUER_ID`**. The Issuer ID shown on the same page.
- **`NOTARY_KEY_P8_BASE64`**. The `AuthKey_<KEY_ID>.p8` file that page lets you download once,
  `base64 -i AuthKey_XXXXXXXXXX.p8 | pbcopy`. The signing action decodes it to
  `$RUNNER_TEMP/notary.p8` (removed on exit), stores the `airflow-release` profile in the
  temporary keychain, and sets `AIRFLOW_NOTARY_PROFILE=airflow-release`. The `engine` job
  receives only the two certificate secrets; the `app` job receives all five.

## Where the files go

The workflow attaches the release folder to the draft GitHub release `v<version>`. The app is
built with `AirflowSetupURL` set to
`https://github.com/galfrevn/airflow/releases/download/v<version>`, which the Makefile also uses as
its default. The draft must be published before that address serves the assets, and the workflow
never publishes it. No public app release has been published yet, so neither that address nor the
Makefile default serves release assets today; a draft release's assets are not reachable until the
owner publishes the draft. Any static host that answers range requests also serves a release;
upload the whole release folder unchanged. `manifest.json` names its files relative to itself,
except the models, which it names by their absolute address on the models release:

```
0.2.0/
  manifest.json
  runtime-<key>-macos-arm64.tar.xz
  core-0.2.0.tar.xz
  Airflow-0.2.0.dmg
  SHA256SUMS
```

Installed, the two archives live side by side:

```
~/Library/Application Support/Airflow/
  runtime/            the interpreter and the third-party packages
  core/               the project's packages, data/ and VERSION
  models/<name>/      each model the manifest lists
  installed.json
```

The app runs `<support>/runtime/bin/python3 -m runtime.server` with `<support>/core` as the
working directory. Every module that finds `data/` from the package's place (the `ROOT` of
`runtime/lang.py`, `runtime/models.py`, `runtime/axtree.py`, `runtime/lessontemplates.py` and the
two `desktop/` modules) resolves to `core/data` in that layout, because each package sits directly
under `core/`.

## How to verify a release

The workflow's `verify` job runs the same checks on the exact files before the draft is created.
It downloads the engine and app artifacts, writes `manifest.json` with `build_manifest.py`, writes
`SHA256SUMS` with `shasum -a 256 Airflow-*.dmg runtime-*.tar.xz core-*.tar.xz manifest.json`, and
runs `verification.py --folder dist --release "$VERSION" --require-signed` with
`AIRFLOW_SIGN_IDENTITY` set from the identity recorded by `app`. It checks that the release folder
holds exactly one `runtime-*-macos-arm64.tar.xz`, one `core-<release>.tar.xz` and one
`Airflow-<release>.dmg`, all regular files; that `manifest.json` is version 1, names this release,
lists the runtime and core archives with matching SHA-256 digests and byte sizes, has unique ids
and non-overlapping destinations, and that every local file it names matches its declared digest
and size; and that `SHA256SUMS` lists exactly the manifest, disk image, runtime archive and core
archive with matching SHA-256 digests. With `--require-signed`, it also refuses a disk image or app
that is unsigned, signed by another Developer ID identity or Apple team, not notarized, rejected by
Gatekeeper or altered, and extracts the runtime archive to verify that it is safe to read and that
every Mach-O binary in it verifies and carries the app's Developer ID authority and
`TeamIdentifier`; the app and main runtime interpreter must also carry the hardened runtime and
the entitlements in `app.entitlements` and `runtime.entitlements`. Remote model URLs are validated
for HTTPS syntax and not fetched.

Run it by hand on a release folder with:

```sh
AIRFLOW_SIGN_IDENTITY="Developer ID Application: Your Name (ABCDE12345)" \
    python tools/packaging/verification.py --folder DIR --release 0.2.0 --require-signed
```

The workflow sets `AIRFLOW_SIGN_IDENTITY` in the `verify` job from the identity recorded by the
`app` job. Without `--require-signed` and with no signing identity in the environment, an unsigned
build is still checked against its own manifest and checksums, and the Apple checks are skipped:
the developer case. If an identity is set, the Apple checks run even without `--require-signed`.
The individual commands stay useful when reading one file:

```sh
# the disk image
codesign --verify --strict Airflow-0.2.0.dmg
xcrun stapler validate Airflow-0.2.0.dmg
spctl --assess --type open --context context:primary-signature -v Airflow-0.2.0.dmg
hdiutil verify Airflow-0.2.0.dmg
codesign -dvvv Airflow-0.2.0.dmg

# the app inside the mounted image
codesign --verify --deep --strict --verbose=2 "/Volumes/Airflow/Airflow.app"
xcrun stapler validate "/Volumes/Airflow/Airflow.app"
spctl -a -vvv -t exec "/Volumes/Airflow/Airflow.app"
codesign -dvvv "/Volumes/Airflow/Airflow.app"

# the SHA-256 digests in SHA256SUMS, then manifest.json, runtime and core (no Apple checks)
(cd DIR && shasum -a 256 -c SHA256SUMS)
python tools/packaging/verification.py --folder DIR --release 0.2.0

# the runtime answers the core protocol, run from the core
mkdir -p /tmp/airflow-runtime /tmp/airflow-core
tar -xJf DIR/runtime-<key>-macos-arm64.tar.xz -C /tmp/airflow-runtime
tar -xJf DIR/core-0.2.0.tar.xz -C /tmp/airflow-core
echo '{"v":1,"type":"hello","client":"release","client_version":"0"}' | \
    (cd /tmp/airflow-core && /tmp/airflow-runtime/bin/python3 -m runtime.server)
```

A local build without a notary profile skips notarization. An ad hoc signature is for development
only. The release workflow requires the certificate and notary credentials and staples both the app
and the disk image. The client verifies each downloaded archive's byte count and SHA-256 against
the manifest before installation, and records the installed digest in `installed.json`.

The local offline disk image has a separate opt-in temporary check, `make verify-offline-dmg` with
exported `IMAGE`, and a harness smoke check, `python3 -m tools.checks.smoke_offline_setup` on an
Apple Silicon Mac with macOS 14 or later. Neither replaces the release verification above; see
[OFFLINE_IMAGE.md](OFFLINE_IMAGE.md#optional-verification).

## Clean install and update checks

Use two disposable macOS accounts on the test machine. Keep the released build available for
recovery. Test the exact image and archives verified by the workflow, from the published release
rather than a draft. If draft assets are inaccessible to setup, record the blocked check and
repeat it when the final URLs are reachable. A local override cannot demonstrate that the public
download works.

1. On a clean account, confirm Gatekeeper accepts the downloaded image and the copied app. Check
   that first launch requests only the expected permissions, verifies the manifest and reaches the
   ready state. Quit and relaunch to confirm the installed core is reusable.
2. On the other account, start from the previous signed release. Choose a language and a local
   budget with synthetic data. Quit, replace the app and verify the new version, preserved
   settings, connection state and the runtime handshake. Check that unchanged archives are reused.
3. In an isolated fixture, interrupt a download and supply a corrupt archive. Confirm the previous
   installation is still usable and that retry verifies the new archive before activation. Never
   replace public assets for this check.

Record both versions, macOS version, hardware tier, image digest and pass or failure for each
step. Keep account details, credentials, recordings and transcripts out of reports.

## Measured

A measurement on 17 Dec 2026 used `nice -n 19 python tools/packaging/build_runtime.py --out ...`
and `nice -n 19 python tools/packaging/build_core.py --out ... --release 0.2.0` on an Apple M3 Pro
(36 GB, macOS 26.3.1), from the checkout at that time, into a scratch folder outside the
repository. The runtime was built with `UV_OFFLINE=1`, so nothing was fetched; no identity was set,
so its Mach-O files were left unsigned. The prune took 155 entries out and all 16 imports the
product needs loaded from the result.

| build | folder (`du -sk`) | archive | archive bytes | seconds |
|---|---:|---|---:|---:|
| runtime | 717,344 KB | `runtime-e9d4e8716187-macos-arm64.tar.xz` | 93,087,928 | 211.1 |
| core | 1,580 KB | `core-0.2.0.tar.xz` | 616,056 | 0.3 |

The runtime archive's SHA-256 in that run was
`1de784e7c37dc69b38174c9b8ad1c7919433f897bc8dcdcdf739365582dc0a2b`. That key and digest belong to
that run. The current key inputs include `uv.lock`, the exact Python patch version and interpreter
executable SHA-256, the uv version, the excluded packages, the runtime packaging scripts,
`runtime.entitlements`, the product imports, the export, prune and install recipe, deployment
target and architecture, so a new build can get a different key and archive name; run
`python tools/packaging/build_runtime.py --key` for the current value.

The runtime folder holds the interpreter and the third-party packages only: no project `runtime/`
or `data/` (those are in the core) and no `torch` (`RUNTIME_EXCLUDES` leaves it out).
`transformers` stays, because `mlx-audio` and `mlx-lm` declare it.

The core build above was run without `--runtime`, so it copied and archived without asking the core
for `ready`. That step runs the project's own code and is covered by the tests.

Compared with the single archive this replaces (1,218,842,624 B folder and 140,317,692 B archive),
the runtime folder is 700 MB and its archive 89 MB, and a one-line fix now rebuilds and downloads
the 0.6 MB core instead of either.
