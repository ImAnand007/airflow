<img src=".github/assets/banner.png" width="100%" alt="Freefall. A voice agent that acts on your computer while you are still speaking. Multilingual.">

<p align="center">
  <a href="LICENSE"><img src="https://shieldcn.dev/badge/license-Apache%202.0.svg?logo=lu:Scale&variant=secondary&mode=dark&font=geist" alt="Apache 2.0 license" /></a>
  <img src="https://shieldcn.dev/badge/runtime-Python%203.12.svg?logo=python&variant=secondary&mode=dark&font=geist" alt="Runtime in Python 3.12" />
  <img src="https://shieldcn.dev/badge/languages-multilingual.svg?logo=lu:Languages&variant=secondary&mode=dark&font=geist" alt="Multilingual" />
</p>

# Freefall

Freefall is an open-source voice agent for macOS. Speak in English or Spanish and it works the Mac
through macOS Accessibility: opening apps, folders, and sites, searching, pressing controls, typing,
scrolling, and running short tasks. It needs macOS 14 or later on Apple Silicon; Windows and Linux
are not implemented, and a signed macOS release is pending. The menu bar client is Swift in `clients/macos/`.

**Use it to** open apps, folders, known sites, and web or in-site searches; press controls, type
into fields, scroll, copy, and follow changes in the front window; write and save notes, use media
controls, or speak consecutive sentences that act on the screen left by the previous one.

## Languages and control

- **English and Spanish**, detected per utterance; Spanish includes Rioplatense voseo and infinitives. Packs live in `data/lang/`.
- **Activation:** hold right Option while speaking by default, use a wake phrase, or listen continuously. Change it in the menu or with `--activation`.
- **Stop** the current command with two presses of Escape. Releasing the activation key finishes dictation and can start an action. Ctrl+C quits the terminal core.

## Optional cloud planning

Freefall is local-first: rules and the local selector decide most requests on the Mac. Cloud planning
is optional; without a configured planner or opt-in, requests stay local.

- **Only on this Mac** prevents cloud escalation, **Automatic** allows it when the local model cannot finish, and a planner account selects the destination.
- Use a stored OpenRouter key in the login keychain (service `freefall`) or an already signed-in Claude or ChatGPT CLI account; a shell key alone is not consent.
- `FREEFALL_CLOUD=0` (or `off`) forces local planning for one run; `FREEFALL_CLOUD=1` allows it.
- Confirmation and execution stay local; `runtime/safety.py`, never a model, decides sending, deleting, paying, password fields, and terminals.

### Privacy when cloud planning is enabled

Each request to an enabled planner can include text: the command transcript and language, the app
name, for a non-private page its address, and, in the default `cloud_sees: content` mode, the window
title, element labels, visible text, non-secure field values and external link hosts. Prior action
lines and their outcomes are sent with their arguments (typed text, opened paths and URLs,
questions), except that a `copy` result is not included for the cloud path and `controls` omits a
drag effect; log redaction does not apply to planner requests. Matching values from `me.yaml` (four
or more characters) and passwords said in that request are replaced with their placeholders before
sending, including inside action lines. Audio and secure-field values are never sent. Private apps
and sites (banks, government, mail, messaging, password managers, terminals, and any added in
settings) stay local; the planner may receive the app name and that the place is private, but not
its title, address, elements or text.

With looking enabled in the app settings or with `FREEFALL_LOOK=1` (`0` turns it off for one run),
API and gateway planners can also receive a picture in `content` mode on turns that need it:
cropped to the page's drawing surface or the window, one pixel per point, marked with rulers and a
grid, and not blurred or redacted inside, up to 16 pictures per request. Subscription CLI planners
are text-only. `cloud_sees: controls` in `data/fast.yaml` sends no picture and omits the window
title, visible texts, field values and content-bearing element labels, but still sends the command
transcript, app name, page address, prior action lines (including typed text or paths after
placeholder hiding) and page text returned for `read`.

Default session logs keep timings, outcomes, action verbs, target labels and app names, while
omitting transcripts, generated text, action details and quoted action arguments;
`FREEFALL_LOG=full` keeps those words in session logs, and `FREEFALL_TRACE` writes planner text for
development. See [privacy notes](documentation/PRIVACY.md).

## Setup

Requirements: macOS 14 or later on Apple Silicon, Python 3.12 or 3.13, and [uv](https://docs.astral.sh/uv/).

```sh
git clone https://github.com/galfrevn/frx.git freefall
cd freefall
uv sync --locked
.venv/bin/python -m runtime --doctor
.venv/bin/python -m runtime --dry-run --text "open notes"
.venv/bin/python -m pytest -q
```

The first run asks for Accessibility, Input Monitoring, Microphone, Screen Recording, and browser
automation permissions. `tools/scripts/setup_models.sh` fetches models, `tools/packaging/build_app.py`
builds the menu bar app, `tools/scripts/local_brain.sh` starts a local llama.cpp planner for
`--brain local`, and `clients/macos/` builds and tests with `swift build` and `swift test`. Tests
use fakes only and need no models or real Mac actions.

**Reproducible setup limits:** A clean clone can install the Python environment and run tests, but it
cannot yet reproduce a working local agent end to end. The custom model packs are not publicly
released: the trained selector (`models/selector`), packed prefilter (`models/prefilter`), and 8-bit
speech pack (`models/stt`). `tools/scripts/setup_models.sh` expects a `models-v1` GitHub
release through `gh` plus public Hugging Face models; without the trained packs, the local selector
fails closed.

## Architecture

```text
mic -> transcription/ -> runtime/live.py -> runtime/fast.py (rules, no model)
  -> action/ (prefilter + small local selector) -> runtime/vision.py (window text when needed)
  -> optional cloud planner -> runtime/executor.py -> runtime/safety.py (confirmation gate)
```

Action lines from `runtime/actions.py` are the contract between decision layers and the executor.
Language-specific words live in `data/lang/`, and the Swift client in `clients/macos/` talks to the
Python core over JSON lines. See [architecture](documentation/ARCHITECTURE.md).

## Useful links

Repository: [galfrevn/frx](https://github.com/galfrevn/frx). Docs: [setup](documentation/SETUP.md), [architecture](documentation/ARCHITECTURE.md), [privacy](documentation/PRIVACY.md), [security](documentation/SECURITY.md), [third-party notices](documentation/THIRD_PARTY.md), [use cases](documentation/USE_CASES.md), [contributing](documentation/CONTRIBUTING.md), and [project rules](AGENTS.md).

## License and notices

Freefall is licensed under Apache-2.0 (see [LICENSE](LICENSE)); MIT terms are in [LICENSE-MIT](LICENSE-MIT). Third-party code, models, fonts, and licenses are in [documentation/THIRD_PARTY.md](documentation/THIRD_PARTY.md); code under `vendor/` keeps its own license.

Inspired by OpenAI Skydive.
