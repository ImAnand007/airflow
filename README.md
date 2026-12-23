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

Airflow is an open-source, multilingual voice agent that drives a Mac. It can start working while
you speak. Most everyday commands run on your Mac with no model. For longer tasks you can connect a
planner: a cloud account or a server of your own.

It needs macOS 14 or later on Apple Silicon, and today it runs from this folder: there is no app to
download yet.

<!-- LAUNCH VIDEO: put the link or the picture of the video on the next line. -->

<br>

## How it works

Say **“Open Notes and type hello.”** Airflow can open Notes while you’re still speaking.
It waits for the app to appear, finds the text field, then types “hello.” If Notes fails to
open, Airflow stops. Opening Notes takes no model. Typing in the app that was just opened takes one:
today, that is the planner you connect.

<br>

![A spoken command can run directly, use on-screen controls or go to an optional cloud service.](.github/assets/architecture.svg)

<br>

- **Familiar commands** like “Open Notes” can run locally as soon as the words are clear.
- **On-screen actions** like “Press Preview” depend on the current window. Airflow reads the
  controls and checks that the button is still there before clicking.
- **Cloud planning** is [optional](#optional-cloud-planning). If you enable it, a planner can
  take on a longer task or help with a step Airflow couldn’t finish locally. It answers with short
  lines such as `press #12`, and your Mac checks and runs each one.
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

## What you can ask for

- **Everyday commands**, with no model: open an app or a site, tabs, windows, scroll, zoom, copy and
  paste, volume, playback, dictated text, or a control by its name.
- **Longer tasks**, with a planner: “find out what year Ada Lovelace was born and write it in this
  note.” What one screen shows and a later one needs is written down, so the planner doesn’t go back
  to look.
- **Something that hasn’t happened yet**: “as soon as the parcel is delivered, press Sign.” The
  planner prepares the press, and your Mac makes it when the words show. While nothing new
  happens a quick model keeps watch, and a stronger one decides when something does.
- **Things that move**: the planner says where to go, and your Mac works the arrow keys. It can
  steer something around walls, place pieces that fall and aim at a point.

<br>

## Setup

The [core](documentation/PORTING.md) is tested on Linux, Windows and macOS.
Live desktop control currently requires macOS 14 or later on Apple Silicon.

### Try it without touching your computer

For the offline demo, use Python 3.12 or 3.13 and [uv](https://docs.astral.sh/uv/). The packages it
installs take about 1.3 GB of disk.

```sh
git clone https://github.com/galfrevn/airflow.git
cd airflow
uv sync --locked
.venv/bin/python -m tools.checks.demo --lang en "open Notes"
```

The demo prints the actions Airflow would take on a simulated desktop. It runs offline
without a microphone, model downloads or control of your computer.

### Talk to your Mac

The two small models trained for Airflow, which pick a control on the Mac, are not published yet.
Without them, what the rules don’t know goes to the account you choose.

```sh
printf '%s\n' "your-openrouter-key" | .venv/bin/python -m runtime.secrets OPENROUTER_API_KEY
.venv/bin/python -m runtime --doctor
.venv/bin/python -m runtime
```

The first line is optional and turns [cloud planning](#optional-cloud-planning) on. The first start
downloads a public speech model, about 2.5 GB. macOS asks you to allow the microphone, Accessibility
and Input Monitoring for your terminal. macOS 27.3 calls the second one System & App Protection
Override. Screen Recording is optional: without it the planner gets no picture. The
[setup guide](documentation/SETUP.md) covers the permissions, other providers, servers on your own
Mac and the menu bar app.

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

You choose the account and the model: a quick one, a strong one, or an open one on a server of
your own Mac. Review [privacy and permissions](documentation/PRIVACY.md) before
[connecting a provider](documentation/INTELLIGENCE.md).

<br>

## Numbers

Measured by us on one MacBook Pro with an M3 Pro, on 22 and 23 December 2026.

| What | Result | How it was measured |
| --- | --- | --- |
| A public benchmark of 15 live tasks, four full passes | 8, 6, 8 and 10 of 15 | On the real screen, one try per task. The web pages were planned with the strongest model, **which is not the default**. The code changed between passes. |
| Everyday commands with no model | 50 of 62 right in Spanish, 52 of 62 in English | Commands the rules were not written for, over **made-up screens**. A rule also acted on at most 3 of 25 Spanish sentences that were not meant for it, and on none of 25 in English. |
| From the last word to the first change on the screen | 0.31 s in the middle case, 0.21 to 0.95 s | Ten commands in one run on the real screen, fed as text: the microphone and the speech model are **not** in the number |
| One turn of a cloud planner, from a quick model to the strongest | 79% to 98% right, first line in 0.7 to 1.9 s, US$0.002 to US$0.025 | 66 recorded turns, sent again to each model |
| Steering, placing and aiming | Over 99% of the targets reached, 4,737 of 4,745 pieces placed, 34 of 36 boards cleared | **Simulated** |

The average of the four passes is 8 of 15. The best one is not what to expect: 15 tasks are few,
some abilities were built while working on these same tasks, and it is not an entry on the
benchmark’s site. The web pages ran on what **Priority** set to **Precision** gives you; one pass of
those ten on the balanced model solved 3.
[Every pass, task by task](documentation/BENCHMARKS.md#fifteen-live-tasks), has its time and its
cost, with the runs that went worse.

You can repeat the second row in about a minute, with no models, network or control of your
computer:

```sh
.venv/bin/python -m benchmark.instant --part heldout --failures
```

<br>

## Limits

- **Long tasks can fail.** The same request can work once and not the next time.
- **Long tasks can cost dollars.** The ten web tasks of a pass cost about US$16 with the strongest
  model. One request stops at US$10 unless you change it in **Settings > Behavior**. See
  [which model runs and what it costs](documentation/INTELLIGENCE.md#which-model-runs-and-what-it-costs).
- **Pictures are sent as they are.** A cloud planner that reads pictures gets the window in front on
  every turn. You can turn that off in **Settings > Screen**.
- **Only macOS for now.** Nothing controls a Windows or Linux desktop yet.

<br>

## Documentation

- [Architecture](documentation/ARCHITECTURE.md) follows a command from speech to execution.
- [Model Context Protocol](documentation/MCP.md) explains how other agents can use the same controls.
- [Benchmarks](documentation/BENCHMARKS.md) has every number with its method.
- [Contributing](documentation/CONTRIBUTING.md) explains how to make and test a change.
- [Documentation index](documentation/README.md) lists all setup, testing and release guides.

<br>

## License

[Apache License 2.0](LICENSE). See [NOTICE](NOTICE) for the original MIT notice and
[third-party licenses](documentation/THIRD_PARTY.md) for bundled components and models.
