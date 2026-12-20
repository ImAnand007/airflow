<img src=".github/assets/banner.jpg" width="100%" alt="Airflow. You speak. Your computer does">

<br>

<p align="center">
  <a href="LICENSE"><img src="https://shieldcn.dev/badge/license-Apache%202.0.svg?logo=lu:Scale&variant=secondary&mode=dark&font=geist" alt="Apache 2.0 license" /></a>
  &nbsp;
  <img src="https://shieldcn.dev/badge/runtime-Python%203.12.svg?logo=python&variant=secondary&mode=dark&font=geist" alt="Runtime in Python 3.12" />
  &nbsp;
  <a href="#languages-and-control"><img src="https://shieldcn.dev/badge/languages-multilingual.svg?logo=lu:Languages&variant=secondary&mode=dark&font=geist" alt="Multilingual" /></a>
  &nbsp;
  <a href="documentation/PORTING.md"><img src="https://shieldcn.dev/badge/core-cross%20platform.svg?logo=lu:Monitor&variant=secondary&mode=dark&font=geist" alt="Cross-platform core" /></a>
</p>

# Airflow

Airflow is an open-source, multilingual voice agent with a cross-platform core.
It can start working on your computer while you speak.

<br>

## How it works

Say **“Open Notes and type hello.”** Airflow can open Notes while you’re still speaking.
It waits for the app to appear, finds the text field, then types “hello.” If Notes fails to
open, Airflow stops.

<br>

![A spoken command can run directly, use on-screen controls or go to an optional cloud service.](.github/assets/architecture.svg)

<br>

- **Familiar commands** like “Open Notes” can run locally as soon as the words are clear.
- **On-screen actions** like “Press Preview” depend on the current window. Airflow reads the
  controls and checks that the button is still there before clicking.
- **Cloud planning** is [optional](#optional-cloud-planning). If you enable it, a planner can
  take on a longer task or help with a step Airflow couldn’t finish locally.
- **Live conversation** is a separate option that streams audio to your chosen provider.
  Your computer still runs the actions and handles stop requests.

<br>

<details open>
<summary>Watch Notes open before the sentence ends</summary>

<br>

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset=".github/assets/trace.svg">
  <img src=".github/assets/trace.gif" width="100%" alt="Airflow opens Notes while you speak and types “hello” once Notes is ready.">
</picture>

[View the still diagram](.github/assets/trace.svg). The animation illustrates the order of events.

</details>

<br>

<details open>
<summary>What if the Preview button disappears?</summary>

<br>

Airflow can read the button names the app provides or look for text in the window.
If it can’t verify the same button in the expected window, it skips the click.

![Airflow finds Preview, checks the window again and skips the click if the button changed.](.github/assets/selector.svg)

</details>

<br>

## Setup

The [core](documentation/PORTING.md) is tested on Linux, Windows and macOS.
Live desktop control currently requires macOS 14 or later on Apple Silicon.

For the offline demo, use Python 3.12 or 3.13 and [uv](https://docs.astral.sh/uv/).

```sh
git clone https://github.com/galfrevn/airflow.git
cd airflow
uv sync --locked
.venv/bin/python -m tools.checks.demo --lang en "open Notes"
```

The demo prints the actions Airflow would take on a simulated desktop. It runs offline
without a microphone, model downloads or control of your computer.

Voice control requires model packs that are distributed separately. Follow the
[setup guide](documentation/SETUP.md) to check availability and grant permissions.
A signed release is pending. The development app appears as **Freefall** in system settings.

<br>

## Languages and control

Hold **right Option** while speaking. Release it to finish the command. Press **Escape twice**
to stop.

Airflow has [25 language packs](data/lang/). English and Spanish have the widest coverage.
The other 23 are experimental. See [example commands](documentation/USE_CASES.md).

> [!IMPORTANT]
> Airflow can act without asking for confirmation, including sending messages and deleting
> files. Use **Guide** mode if you want it to show you what to do without taking those actions.

<br>

## Optional cloud planning

Cloud planning is off by default. If you enable it, your provider can receive the transcript,
window text, action history and, depending on your settings, screenshots. Live conversation
is a separate opt-in mode that streams microphone audio and shares window images by default.

Review [privacy and permissions](documentation/PRIVACY.md) before
[connecting a provider](documentation/INTELLIGENCE.md).

<br>

## Documentation

- [Architecture](documentation/ARCHITECTURE.md) follows a command from speech to execution.
- [Model Context Protocol](documentation/MCP.md) explains how other agents can use the same controls.
- [Contributing](documentation/CONTRIBUTING.md) explains how to make and test a change.
- [Documentation index](documentation/README.md) lists all setup, testing and release guides.

<br>

## License

[Apache License 2.0](LICENSE). See [NOTICE](NOTICE) for the original MIT notice and
[third-party licenses](documentation/THIRD_PARTY.md) for bundled components and models.
