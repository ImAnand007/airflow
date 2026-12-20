<img src=".github/assets/banner.jpg" width="100%" alt="Airflow. You speak. Your computer does">

# Airflow

Airflow is an open-source voice agent for macOS. It can start working on your Mac while you speak.

## How it works

Say **“Open Notes and type hello.”** Airflow can open Notes while you’re still speaking.
It waits for the app to appear, finds the text field, then types “hello.” If Notes fails to
open, Airflow stops.

![A spoken command can run directly, use on-screen controls or go to an optional cloud service.](.github/assets/architecture.svg)

- **Familiar commands** like “Open Notes” can run on your Mac as soon as the words are clear.
- **On-screen actions** like “Press Preview” depend on the current window. Airflow reads the
  controls and checks that the button is still there before clicking.
- **Cloud planning** is [optional](#optional-cloud-planning). If you enable it, a planner can
  take on a longer task or help with a step your Mac couldn’t finish.
- **Live conversation** is a separate option that streams audio to your chosen provider.
  Your Mac still runs the actions and handles stop requests.

<details open>
<summary>Watch Notes open before the sentence ends</summary>

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset=".github/assets/trace.svg">
  <img src=".github/assets/trace.gif" width="100%" alt="The Mac opens Notes while you speak and types “hello” once Notes is ready.">
</picture>

[View the still diagram](.github/assets/trace.svg). The animation illustrates the order of events.

</details>

<details open>
<summary>What if the Preview button disappears?</summary>

Airflow can read the button names the app provides or look for text in the window.
If it can’t verify the same button in the expected window, it skips the click.

![The Mac finds Preview, checks the window again and skips the click if the button changed.](.github/assets/selector.svg)

</details>

## Setup

You need an Apple Silicon Mac running macOS 14 or later, Python 3.12 or 3.13 and
[uv](https://docs.astral.sh/uv/). A signed release is pending.

```sh
git clone https://github.com/galfrevn/airflow.git
cd airflow
uv sync --locked
.venv/bin/python -m tools.checks.demo --lang en "open Notes"
```

The demo prints the actions Airflow would take on a simulated desktop. It runs offline
without a microphone, model downloads or control of your Mac.

Voice control requires model packs that are distributed separately. Follow the
[setup guide](documentation/SETUP.md) to check availability and grant permissions.
The development app still appears as **Freefall** in macOS settings.

## Languages and control

Hold **right Option** while speaking. Release it to finish the command. Press **Escape twice**
to stop. English and Spanish have the widest coverage. The other 23 language packs are
experimental. See [example commands](documentation/USE_CASES.md).

> [!IMPORTANT]
> Airflow can act without asking for confirmation, including sending messages and deleting
> files. Use **Guide** mode if you want it to show you what to do without taking those actions.

## Optional cloud planning

Cloud planning is off by default. If you enable it, your provider can receive the transcript,
window text, action history and, depending on your settings, screenshots. Live conversation
is a separate opt-in mode that streams microphone audio and shares window images by default.

Review [privacy and permissions](documentation/PRIVACY.md) before
[connecting a provider](documentation/INTELLIGENCE.md).

## Documentation

- [Architecture](documentation/ARCHITECTURE.md) follows a command from speech to execution.
- [Model Context Protocol](documentation/MCP.md) explains how other agents can use the same controls.
- [Contributing](documentation/CONTRIBUTING.md) explains how to make and test a change.
- [Documentation index](documentation/README.md) lists all setup, testing and release guides.

## License

[Apache License 2.0](LICENSE). See [NOTICE](NOTICE) for the original MIT notice and
[third-party licenses](documentation/THIRD_PARTY.md) for bundled components and models.
