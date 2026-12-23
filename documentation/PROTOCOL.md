# The core and its clients

Airflow is two programs. The **core** (Python, in this repository's `runtime/`, `action/`, and
`transcription/`) hears, decides, and acts. A **client** is the part a person sees on one operating
system: the menu bar item, first-run screens, settings, and the layer that shows what was heard and
what is about to be touched. The macOS client lives in `clients/macos/` and is written in Swift. A
client for another system speaks the same protocol and needs nothing else from the core.

The contract is this document, the examples in `protocol/fixtures/messages.json`, and the schema in
`protocol/airflow-protocol.v1.json`. The examples fall into five groups: what a client sends
(`client_to_core`), what the core sends (`core_to_client`), records of an unknown type that are
skipped (`ignored`), records of a known type with an unknown field that are read as if the field
were absent (`tolerated`, where `record` is read `as` the other), and records that must be refused
(`rejected`). The core's tests and every client's tests read the same examples, so a change one side
does not understand fails a test on that side.

## Transport

- The client starts the core as its child (`python -m runtime.server`) and talks to it over the
  child's standard input and output. There is no socket, no port, and no file another program could
  open, so there is nothing to authenticate.
- Each record is one JSON object on one line, encoded as UTF-8 and ended by `\n`. A record is at
  most 1 MiB.
- The core's standard output carries records and nothing else. Logs go to standard error.
- Both sides ignore records whose `type` they do not know and fields they do not know. That is how a
  newer core and an older client keep working together.
- A malformed record, a wrong `v`, or an invalid field value is refused; the `rejected` examples
  must fail on both sides.
- When the client closes its end of the pipe, the core stops all work and exits. When the core
  exits, the client shows that it stopped and never acts on a half-read record.

Every record has `v` (the protocol version, the integer `1`) and `type`.

## From the client to the core

| type | fields | meaning |
|---|---|---|
| `hello` | `client` (string), `client_version` (string) | Handshake. The core answers `ready`. |
| `start` | | Begin listening the way the settings say: held key, wake phrase, or always. |
| `stop` | | Stop listening and stop any command in progress. |
| `cancel` | | Stop the current command and keep listening (the stop button). |
| `say` | `text` (string), `lang` (optional string) | A request typed instead of spoken. |
| `settings_set` | `changes` (object: any of `language`, `activation`, `hold_key`, `cloud`, `account`, `background`, `show_targets`, `look`, `mode`, `speak_replies`, `conversation`, `look_always`, `judge`, `judge_model`, `look_strict`, `idle_release`, `metrics`, `most_usd`, `shipped_skills`) | Change settings. The core answers `settings`. |
| `key_set` | `vendor` (string), `value` (string) | Store one vendor's API key in Airflow's own keychain entry. The value is never echoed, logged or reported back. The core answers `accounts`, or `error` when the vendor has no key or the value is not a single line. |
| `models_list` | `vendor` (string) | Ask for the model ids a vendor offers. The core answers `models`. |
| `history_clear` | | Forget what was learned from past requests: stored plans, the last run, and the decision log. The core answers `history_cleared`. |
| `learned_list` | | Ask what was learned. The core answers `learned`. |
| `learned_export` | `path` (string) | Write the learned skills that worked to a file another person can import. The core answers `learned`, or `error` when nothing can be shared or the file cannot be written. |
| `learned_import` | `path` (string) | Add what such a file holds to what was learned. The core answers `learned`, or `error` when the file is unsafe or holds nothing. |
| `profile_reload` | | Read the person's data file again after it is saved. |
| `confirm_reply` | `id` (string), `accept` (boolean) | The person's answer to a `confirm_request`. |
| `permissions_check` | | Request a fresh `permissions` record. |
| `quit` | | Stop and exit. The core answers `bye`. |

Settings values: `language` is a language pack code or `auto` and is saved in the settings file, so
it survives a core restart and is left unchanged by partial updates; `activation` is `hold`, `wake`,
or `always`; `hold_key` is a key name from `data/activation.yaml`; `cloud` is `auto` (Automatic) or
`off` (Only on this Mac); `account` is `auto`, `none`, a vendor name from `accounts.vendors`, or a
vendor with its model (`groq:some-model`). `auto` takes the first available of a stored key,
`claude` and `chatgpt`. An `account`-only change keeps the saved `cloud` choice, so an explicit
`off` stays `off`; send `cloud` as well to change it. Setting `account` to `none` saves
`cloud: off`. The core answers with the resulting settings; an unknown language, key name or
account is left unchanged. Credentials never travel in a protocol record: a key is stored with
`key_set` and only the resulting `accounts` record comes back. See
[Accounts, budgets and usage](INTELLIGENCE.md).

`background` keeps commands working in their window while another app is in front; it is on by
default. `show_targets` shows the pointer glide and the ring over what is about to be touched.
`mode` is `act` or `guide` (show and explain, never change the Mac; the policy, prompt and steps
are in `runtime/guide/`, and the command loop reads the saved mode before every action).
`speak_replies` says whether answers, questions and notes are spoken as well as shown; it is on by
default and its policy is `runtime/speak.py`. `conversation` chooses the continuous audio conversation: `off` (the
shipped default), `gemini` or `openai`; its backend needs the matching key and the microphone.
If the session fails, `ready` and `settings` can include `conversation_failed: true` inside
`settings`. The selected backend stays saved while the ordinary command loop takes over.
Send the same `conversation` choice again to retry, or choose `off` to disable it. The failure
flag is transient and output only.

`look` is saved and on by default: when it is on and `cloud_sees` is `content`, a turn of a cloud
planner that accepts a picture carries one picture of the window in front
(`data/fast.yaml: look.always`), from any vendor of `data/providers.yaml` whose model reads images
or the native Anthropic Messages brain. A connected planner on a server of this Mac can be given it
too, and that picture does not leave the Mac. Subscription programs (`claude` and `chatgpt`) and a
dry run never receive one. A read with sensitive content and pixels that read as
sensitive block that picture only while `look_strict` is true; it is saved and off by default, so
the shipped `data/fast.yaml: look.strict` stands until the person changes it. `look_always` is
saved and on by default and governs the live conversation: it sends the picture of the window as it
changes, and it is separate from `look` and `data/fast.yaml: look.always`, which govern the command
loop.

`judge` is saved and on by default: it says whether a fast model checks that a task ended as asked
and whether it finished early (`runtime/judge/`); off means
every such question is answered by the deterministic local fallback. `judge_model` is the model
that check uses, a single line with no control characters; it is empty by default and an empty value
reuses the planner's own model. The judge stays advisory: it never classifies risk or changes the
execution policy. `idle_release` is saved and on by default: off keeps the always-loaded local
models (speech, selector, prefilter) in memory instead of letting them go after
`data/fast.yaml: memory.idle_release_s`. `metrics` is saved and on by default: off stops usage and
timings from being recorded in the local usage log and metrics database. `most_usd` is the most
dollars one request may spend, a number from 0 to 1000 where 0 means no limit; it is saved, the shipped
`data/fast.yaml: long_task.most_usd` (10) stands until the person changes it, and it is read when a
request starts. `shipped_skills` says whether the skills that came with the app are known; it is saved,
the shipped `data/fast.yaml: world.bundled` (on) stands until the person changes it, and it is read each
time what is known is loaded.

## From the core to the client

| type | fields | meaning |
|---|---|---|
| `ready` | `core_version`, `settings` (object), `languages` (array of codes), `accounts` (object: `claude`, `chatgpt` and `key` availability flags, each boolean, and `vendors`, one entry per account with `name`, `key_env`, `local` and `usable`) | The answer to `hello`. |
| `accounts` | `accounts` (object: the same shape as in `ready`) | The accounts after a key was stored or the availability changed. |
| `models` | `vendor` (string), `ids` (array of strings) | An unavailable local server returns an empty list. Remote listings can fall back to the shipped menu. |
| `state` | `value`: `loading`, `idle`, `listening`, `thinking`, `acting`, or `stopped`; optional `background` (`{"app": name}`: the command works on a window that is not in front), `checking` (boolean: a fast model is checking whether the current task is done), `guiding` (boolean: the current command runs under guide behaviour, whatever the saved mode), `failed` (boolean, true on the `idle` that ends a command that failed or was halted; an `error` alone does not say so, since it can also be a notice or belong to something else) and `spent` (object, on the `idle` that ends a command which asked a cloud model: `model`, the one that took most of its turns; optional `cost_usd`, the dollars its planner calls cost, as the provider told them or estimated from their tokens; optional `cost_unknown`, true when some call was charged and nothing tells how much) | What the core is doing. |
| `transcript` | `text`, `lang`, `final` (boolean) | What was heard so far. While a secure input field is active the text is masked, and spoken passwords are hidden as well. |
| `action` | `line` (the action line's verb or its redacted form with quoted arguments replaced unless `AIRFLOW_LOG=full`), `status`; optional `description` (one short sentence in the interface language, which may name the target control), `app` (the app it acted in), `step` and `of` (its number and the total when the plan's length is known), `count` (how many times a repetition ran) | One step and how it came out. |
| `answer` | `text`, `lang` | The response to show until dismissed or its reading time expires. |
| `confirm_request` | `id`, `question`, `risk` (`send`, `delete`, `pay`, `credentials`, `terminal`, `install`, `model`, `board`), `timeout_s`; optional `detail` (what the question is about: the control and the app) | Something that needs a yes. No `confirm_reply` in time counts as no. |
| `confirm_closed` | `id`, `reason` (`answered`, `timeout`, `cancelled`) | The question is over; remove it from the screen. |
| `overlay` | `op`: `ring` (`frame`, `label`, `ms`), `draw` (`shape`, `frame`, `label`, optional `ms`), `note` (`text`, optional `frame`, optional `ms`), or `clear` | What to show over the screen. `frame` is `[x, y, width, height]` in global points with origin at the top left. See "Marks" below. |
| `download` | `name`, `done`, `total` (bytes) | Models being fetched on first start. `done == total` ends it. |
| `permissions` | `accessibility`, `microphone`, `screen_recording`, `automation`, each `granted`, `denied`, or `unknown` | What macOS allows the app. For compatibility, protocol v1 keeps `automation` for the Input Monitoring state; it is not the browser automation permission. |
| `settings` | `settings` (object) | The settings after a change. |
| `history_cleared` | `entries` (integer) | The answer to `history_clear`: how many stored entries were removed. |
| `learned` | `file` (the path of the file it is kept in), `apps` (array, one entry per app with `name` and `skills`, the number of skills that can run); optional `shipped` (integer: how many more can run because they came with the app, 0 while `shipped_skills` is off) and `shared` (integer: how many skills an export wrote or an import added) | The answer to the three `learned_` requests. |
| `level` | `value` (number from 0 to 1) | The microphone's loudness while the core listens, about twelve times a second. Never the audio. |
| `looked` | `app` (the app whose window was pictured), `surface` (boolean: the picture shows a drawing surface of a page, not the whole window) | Sent before a picture of the screen is given to a cloud planner that accepts one; a client shows it. Never the picture or the window's text. |
| `warning` | `message` | Something the person should know; the core goes on. |
| `error` | `message`, `fatal` (boolean); optional `reason` (string; `needs_model`: the request needs a model and no account is connected, so a client can lead to its accounts) | Something failed. The core exits after a fatal error. |
| `bye` | | The last record before the core exits on `quit`. |

`checking` and `guiding` are optional and independent of the state machine: an older client ignores
them. `checking` is present only while a judge request for the current task is in flight, and it goes
away on the next `state` that omits it, including when that request times out, fails or the command is
stopped. `guiding` is present while the current command runs under guide behaviour, whether the person
saved guide mode or the words asked to be shown how to do something; the `idle` state that ends the
command, and `stopped`, omit it. Neither changes what the core runs or how it classifies risk.
A command with no `spent` made no cloud planner call; a client does not claim more than that, since a
draft that was dropped, the judge or a live conversation may have used one.

## Marks

What the core asks a client to show over the screen, so the person can follow it and so it can
point things out instead of doing them. None of it takes the pointer or the keyboard: the layer is
click-through.

- `ring`: the element about to be touched, for `ms` milliseconds.
- `draw`: a mark on an element's frame. `shape` is `circle`, `box`, `underline`, `highlight` (a
  translucent band over it), `arrow` (pointing at it, with the label at the tail), or `text` (with
  the label beside it). `label` may be empty.
- `note`: a short text in a bubble. With a `frame` it sits beside that element; without one it sits
  where the client shows what was heard.
- `ms`: how long a `draw` or a `note` stays, in milliseconds. Without it the client uses its own
  default: six seconds for a drawing and five for a note. Marks add up until they expire or are
  cleared; the macOS client keeps the newest 24 marks and four notes.
- `clear`: every mark and note goes away now.

A shape a client does not know is drawn as `box`, so a newer core still points at the right place
on an older client.

## What never crosses

Audio, screen pictures, the element list, page text and window titles never travel to a client;
they stay on the core side, or go to a provider the person chose. A live conversation sends the
microphone audio, and the pictures it takes, to its own backend (Gemini Live or OpenAI Realtime);
that connection is chosen by the `conversation` setting and its key, separately from the planner.
A picture of the screen is given to a cloud planner that accepts one only when cloud planning is
enabled by consent, `look` is on, and `cloud_sees` is `content`; it goes from the core to the
planner, never to a client: the client is only told when one is about to be sent (`looked`, with
the app name and a surface flag, never the picture). Looking is on by default, so a picture of the
window in front goes with every turn of that planner. A read with sensitive content and pixels that
read as sensitive block that picture only while `look_strict` is true (saved and off by default,
matching the shipped `data/fast.yaml: look.strict`). Subscription programs are text-only and never
receive a picture.

A client does receive what was heard or typed as `say` (masked for secure input and spoken
passwords), which step ran and its short description (which may name the target control), the
answer to show, confirmation questions and details (which may name the control and app), overlay
marks and notes (which may carry a control label or text), errors and warnings, the app name
when work continues in a background window, and the names of the apps where something was learned
when it asks for them. These are display fragments, not a dump of the window.
The menu bar service runs directly and sends no confirmation requests by default. Embedders
can opt into the confirmation protocol with a timeout. Only a matching pending request can
receive a reply.

## Changing the protocol

Add a field or a record type and both sides keep working, because unknown fields and types are
ignored. Update the schema and shared examples with the change. Changing what an existing field
means, or removing one, requires a new version: bump `v`, add
`protocol/airflow-protocol.v2.json`, and keep the old examples passing until no client needs them.
