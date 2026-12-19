# Releasing Freefall

A release is built by the GitHub Actions workflow in `galfrevn/frx` that runs the five commands
below into a single folder. It turns a clean checkout into the runtime archive, the core archive,
the manifest and `SHA256SUMS`, plus a signed disk image. Model archives are published separately
(see [The models](#the-models)).

Packaging runs on an Apple silicon Mac with [uv](https://docs.astral.sh/uv/) and the Xcode command
line tools, and never opens an app or a window. `X` below is the release string carried by
`pyproject.toml` (0.2.0 today); `--release` overrides it. The local commands below use `python`;
the workflow runs each step through `uv run --no-project` with the small package set it needs.

The workflow runs on a pushed tag `v<version>` or on a manual `workflow_dispatch` with a version
input. Before creating a draft, it runs these jobs:

- `version` validates the event and version. A pushed tag must be a `v<version>` tag. A manual
  release must run on `main` or on the matching `v<version>` tag; the input must be a single-line
  version whose base (major, minor, patch) matches `pyproject.toml`. Either form accepts safe
  pre-release and build suffixes. A manual run does not push a tag.
- `python`, `swift` and `quality` call the reusable workflows `python.yml`, `swift.yml` and
  `quality.yml`, the same checks CI runs: the Python suite on Linux, macOS and Windows, the Swift
  tests and release build, and ruff, actionlint, link checks, Python compilation, shell syntax and
  whitespace checks for pull requests. They get read-only permissions and no secrets.
- `preflight` depends on `version` and the three checks. It refuses the whole workflow when one of
  the five signing secrets below is missing, or when a required model is not published. It
  receives only presence flags for the secrets.
- `engine` builds the runtime and core archives with a signing identity.
- `app` builds, signs and notarizes the disk image, and checks the signature and staple.
- `verify` reads the exact files the draft would publish and refuses to let it be created unless
  the disk image is signed by the expected identity, notarized, accepted by Gatekeeper and
  unaltered, and the manifest and checksums match the archives byte for byte.
- `draft` is the only job with write permission. It creates the GitHub release `v<version>` as a
  draft with `--draft --target "$GITHUB_SHA"`, so the draft points at the exact workflow commit,
  and attaches the disk image, runtime, core, manifest and checksums. The owner publishes the
  draft after review; the workflow never publishes it or marks it latest.

To try a build without secrets, use `build_dmg.py --dry-run`, `make dmg-plan` or run the commands
below in a scratch folder; never the release workflow.

## Why there are two archives

The runtime holds what changes when a dependency changes: the standalone CPython that `uv python`
knows, the packages `pyproject.toml` names and the Mach-O files that are signed. The core holds
what changes with every release: the project's packages, the data they read and `VERSION`.

They are separate so that a one-line fix rebuilds and re-downloads the small core instead of the
whole interpreter. The runtime is cached by its build key, twelve hex characters over `uv.lock`,
the Python version, the packages left out, the prune rules and the imports the product needs; the
same inputs always give the same key and the same archive name. The core is named after the
release, because a release always changes it.

## The five commands

**1. The runtime key.** Prints the key and builds nothing. The workflow uses it to cache the
runtime archive between runs.

```sh
python tools/packaging/build_runtime.py --key
```

It needs only `packaging` and the standard library, so it runs before anything is installed.

**2. The runtime.** Copies the standalone CPython, installs `pyproject.toml`'s dependencies into
it, prunes what a user never runs, imports what the product needs, signs every Mach-O file when
`FREEFALL_SIGN_IDENTITY` is set and writes `DIR/runtime-<key>-macos-arm64.tar.xz`. The project's
code and data are not copied into it: they are the core.

```sh
nice -n 19 python tools/packaging/build_runtime.py --out DIR
```

`torch` is left out by default (`release.py`: `RUNTIME_EXCLUDES`); `--without NAME` adds to that
list, and a package named there stays out even when another package requires it. `--python 3.13`
builds against another interpreter version. The last three lines are `archive`, `sha256` and
`bytes`.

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

**5. The disk image.** Builds the Swift app with `clients/macos/scripts/build-app.sh`, writes the
release, the manifest address (`FreefallSetupURL`, the key the client reads) and the usage strings
into `Freefall.app`'s property list, signs it with a hardened runtime, draws the disk image window
background with the cloud motif and makes `DIR/Freefall-X.dmg` with `dmgbuild`. With a signing
identity and notary profile, the build submits a temporary ZIP of the app and staples the app
before assembling the disk image. It then signs, notarizes and staples the image.

```sh
FREEFALL_SETUP_URL=https://example.org/freefall/0.2.0/ \
FREEFALL_SIGN_IDENTITY="Developer ID Application: Your Name (ABCDE12345)" \
FREEFALL_NOTARY_PROFILE=freefall-release \
nice -n 19 python tools/packaging/build_dmg.py --out DIR --release X
```

`--dry-run` prints every command and runs none. A notary profile requires a signing identity.
`FREEFALL_SETUP_URL` points to the folder containing `manifest.json`. Local signing settings are
described under [Signing credentials and secrets](#signing-credentials-and-secrets).

### Local disk image builds with the Makefile

The Makefile provides an ad hoc local disk image setup that builds only the client image, not the
runtime, core, manifest or checksum list. It reads `VERSION` from `pyproject.toml` and defaults
`FREEFALL_SETUP_URL` to `https://github.com/galfrevn/frx/releases/download/v$(VERSION)`; set the
variable in the environment to point the app elsewhere.

- `make dmg-plan` unsets `FREEFALL_SIGN_IDENTITY` and `FREEFALL_NOTARY_PROFILE` and runs
  `.venv/bin/python tools/packaging/build_dmg.py --dry-run --release "$(VERSION)"`. It prints
  every command and runs none.
- `make dmg` runs `uv run --locked --group release python tools/packaging/build_dmg.py --release
  "$(VERSION)"` with the configured local signing options. Without credentials it produces an ad
  hoc signed app and an unsigned, unnotarized image.

Neither target replaces the release workflow. Use the five commands above to build the engine,
core and manifest for a complete local release folder.

## The models

The project's own models (`selector`, `prefilter`) and the packed speech model (`stt`) are packed
and uploaded once per set of models, by the owner, never by the workflow. Run `gh` from a checkout
of `galfrevn/frx` (or otherwise make `gh repo view` name that repository); the repository comes
from `gh`, not from the command:

```sh
nice -n 19 python tools/packaging/publish_models.py --tag models-v1 --dry-run
nice -n 19 python tools/packaging/publish_models.py --tag models-v1
```

It packs the models with `tools/scripts/pack_models.py`, makes one `<name>-<sha8>.tar.xz` each
(xz level 1 on every core: weights barely compress, so the level buys nothing), uploads them as
assets of the GitHub release `--tag` (creating it as a pre-release when it does not exist) and
writes `data/models.release.json` with the tag and the manifest item of every model, each with its
absolute download address
(`https://github.com/galfrevn/frx/releases/download/<tag>/<file>`). Commit that file: the
workflow's `build_manifest.py` copies those items into the manifest as they are, so the release
folder holds no model archive at all. Model licenses and attribution are recorded in
[THIRD_PARTY.md](THIRD_PARTY.md).

Before packaging, the `preflight` job checks each required model appears exactly once, with both
titles, archive kind, required flag, target and exact `<slug>-<sha8>.tar.xz` URL under
`galfrevn/frx`. With read-only access, `gh api` checks the repository is public and the tag is
published (a pre-release is fine, a draft is not). Each uploaded asset must match its URL, byte
count and complete SHA-256 digest. A missing or unreadable `data/models.release.json` or stale
assets blocks the build. If the file or assets are stale, run
`python tools/packaging/publish_models.py --tag models-v2` with a fresh tag and commit the
generated file before tagging the app. Never fill in hashes by hand.

`--dry-run` prints every `gh` command and leaves `data/models.release.json` unchanged.

The public speech models that are not packed are downloaded by the core the first time they are
asked for and are not part of a release.

Until the owner has published the models and committed `data/models.release.json`, `preflight`
blocks the release workflow, and there is no standalone runtime for a clean Mac. The disk image
carries only the Swift client; first launch needs a published release's `manifest.json`, runtime,
core and every required model, all reachable from the app's `FreefallSetupURL`. A local
`make dmg` build or a draft release is not a standalone installation.

## Signing credentials and secrets

Local builds read signing settings from the checkout or the environment; the release workflow on
`galfrevn/frx` reads five repository secrets. None of them is committed: `.secrets/` and `*.p12`,
`*.p8`, `*.key` and `*.pem` are gitignored.

Locally, `.secrets/freefall-signing-identity` holds only the 40-character fingerprint of one
`Developer ID Application` identity; the private key stays in the login Keychain. Use the
fingerprint from `security find-identity -v -p codesigning`. Both the standalone app script and
the disk image builder read this file. `FREEFALL_SIGN_IDENTITY` takes precedence and accepts the
identity string used by `codesign` (the workflow uses the certificate common name).
`FREEFALL_NOTARY_PROFILE` names a `notarytool` profile, normally `freefall-release`, created in
the local Keychain with `xcrun notarytool store-credentials freefall-release --key <path>
--key-id "$NOTARY_KEY_ID" --issuer "$NOTARY_ISSUER_ID"`. A malformed fingerprint or unavailable
signing key stops the build. With no identity configured, the app uses an ad hoc signature,
runtime Mach-O files are left unsigned and macOS may request permissions again after each
rebuild. The disk image is signed when an identity is configured; notarization also requires a
notary profile.

Five secrets are required; `preflight` blocks the workflow when any is absent.

- **`MACOS_CERTIFICATE_P12_BASE64`**. In Keychain Access, export the `Developer ID Application`
  certificate *with its private key* as a `.p12` with a password, then
  `base64 -i DeveloperID.p12 | pbcopy`. The signing action decodes it to
  `$RUNNER_TEMP/certificate.p12`, imports it into a temporary keychain
  (`$RUNNER_TEMP/release.keychain-db`, `security import ... -T /usr/bin/codesign`), removes the
  file and sets `FREEFALL_SIGN_IDENTITY` to the identity's common name from
  `security find-identity -v -p codesigning`.
- **`MACOS_CERTIFICATE_PASSWORD`**. The password chosen for that `.p12` export.
- **`NOTARY_KEY_ID`**. App Store Connect, Users and Access, Integrations, App Store Connect API:
  the ten-character Key ID of an API key with the Developer role.
- **`NOTARY_ISSUER_ID`**. The Issuer ID shown on the same page.
- **`NOTARY_KEY_P8_BASE64`**. The `AuthKey_<KEY_ID>.p8` file that page lets you download once,
  `base64 -i AuthKey_XXXXXXXXXX.p8 | pbcopy`. The signing action decodes it to
  `$RUNNER_TEMP/notary.p8`, creates the profile with `xcrun notarytool store-credentials
  freefall-release --key <path> --key-id "$NOTARY_KEY_ID" --issuer "$NOTARY_ISSUER_ID"`, removes
  the file and sets `FREEFALL_NOTARY_PROFILE=freefall-release`.

## Where the files go

The workflow attaches the release folder to the draft GitHub release `v<version>`. The app is
built with `FreefallSetupURL` set to
`https://github.com/galfrevn/frx/releases/download/v<version>`, which the Makefile also uses as
its default. The draft must be published before that address serves the assets. Any static host
that answers range requests also serves a release; upload the whole release folder unchanged.
`manifest.json` names its files relative to itself, except the models, which it names by their
absolute address on the models release:

```
0.2.0/
  manifest.json
  runtime-<key>-macos-arm64.tar.xz
  core-0.2.0.tar.xz
  Freefall-0.2.0.dmg
  SHA256SUMS
```

Installed, the two archives live side by side:

```
~/Library/Application Support/Freefall/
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
It refuses a disk image that is not signed by the recorded identity, notarized, accepted by
Gatekeeper or unaltered, or a manifest or checksum file that does not match the archives. Run it
by hand on a release folder with:

```sh
python tools/packaging/verification.py --folder DIR --release 0.2.0 --require-signed
```

Without `--require-signed` and with no signing identity in the environment, an unsigned build is
still checked against its own manifest and checksums, and the Apple checks are skipped: the
developer case. The individual commands stay useful when reading one file:

```sh
# the disk image
xcrun stapler validate Freefall-0.2.0.dmg
spctl -a -vvv -t install Freefall-0.2.0.dmg
hdiutil verify Freefall-0.2.0.dmg

# the app inside it
codesign --verify --deep --strict --verbose=2 "/Volumes/Freefall/Freefall.app"
codesign -d --entitlements - "/Volumes/Freefall/Freefall.app"

# the manifest and the digests it names (the absolute model urls are fetched, not read)
python -c "import json; d=json.load(open('DIR/manifest.json')); \
[print(f['url']) for f in d['items'] if f['url'].startswith('http')]"
python -c "import json,hashlib,pathlib as p; d=json.load(open('DIR/manifest.json')); \
[print(f['url']) for f in d['items'] if not f['url'].startswith('http') \
 and f['sha256']!=hashlib.sha256((p.Path('DIR')/f['url']).read_bytes()).hexdigest()]"

# the runtime answers the core protocol, run from the core
tar -xJf DIR/runtime-<key>-macos-arm64.tar.xz -C /tmp/freefall-runtime
tar -xJf DIR/core-0.2.0.tar.xz -C /tmp/freefall-core
echo '{"v":1,"type":"hello","client":"release","client_version":"0"}' | \
    (cd /tmp/freefall-core && /tmp/freefall-runtime/bin/python3 -m runtime.server)
```

A local build without a notary profile skips notarization. An ad hoc signature is for development
only. The release workflow requires both credentials and staples both the app and the disk image.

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

Both builds were `nice -n 19 python tools/packaging/build_runtime.py --out ...` and
`nice -n 19 python tools/packaging/build_core.py --out ... --release 0.2.0` on 17 Dec 2026, on an
Apple M3 Pro (36 GB, macOS 26.3.1), from this checkout, into a scratch folder outside the
repository. The runtime was built with `UV_OFFLINE=1`, so nothing was fetched; no identity was set,
so its Mach-O files were left unsigned. The prune took 155 entries out and all 16 imports the
product needs loaded from the result.

| build | folder (`du -sk`) | archive | archive bytes | seconds |
|---|---:|---|---:|---:|
| runtime | 717,344 KB | `runtime-e9d4e8716187-macos-arm64.tar.xz` | 93,087,928 | 211.1 |
| core | 1,580 KB | `core-0.2.0.tar.xz` | 616,056 | 0.3 |

The runtime archive's SHA-256 was
`1de784e7c37dc69b38174c9b8ad1c7919433f897bc8dcdcdf739365582dc0a2b`.

The runtime folder holds the interpreter and the third-party packages only: no project `runtime/`
or `data/` (those are in the core) and no `torch` (`RUNTIME_EXCLUDES` leaves it out).
`transformers` stays, because `mlx-audio` and `mlx-lm` declare it.

The core build above was run without `--runtime`, so it copied and archived without asking the core
for `ready`. That step runs the project's own code and is covered by the tests.

Compared with the single archive this replaces (1,218,842,624 B folder and 140,317,692 B archive),
the runtime folder is 700 MB and its archive 89 MB, and a one-line fix now rebuilds and downloads
the 0.6 MB core instead of either.
