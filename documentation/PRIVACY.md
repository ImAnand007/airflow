# Privacy

The principle is simple: **what you say, see and type stays on your computer**, except for the
explicit cloud planner and the optional screen picture described below. This page states exactly
what can leave the Mac, when, and how to turn it off. If the code and this page disagree, the code
wins and an issue should be opened.

## What never leaves the machine

- Microphone audio and window pixels. Local OCR and the local pointer model (`runtime/vision.py`)
  run on this Mac, and no picture of the screen is sent as shipped; the picture that can leave
  when looking is on is described under "Looking at the screen".
- Passwords and secure fields. Secure fields are never read or serialized, and passwords said
  aloud are masked before they reach any rule, model, report or log (see below). Credential
  controls, card-like numbers and sensitive phrases block screen capture for looking.
- Private apps and sites: banks, government and tax sites, mail, messaging, password managers and
  terminals (`private: true` in `data/sites.yaml`; `private_host_suffixes` and `private_bundles`
  in `data/fast.yaml`), plus any app or site added in settings (`private_apps` and `private_sites`,
  matched by bundle id or host suffix). Their content stays local even when the cloud planner is
  enabled; the local selector still works there, and when it cannot finish the agent says so and
  does nothing.
- With `--brain mlx` or `--brain local`, nothing leaves the Mac. `--brain local` talks only to a
  local llama.cpp server on `127.0.0.1`.

## Fail closed local by default

- `selector.make()` and the default runtime path use the local MLX selector. If the trained
  weights are missing (`models/selector` is absent or empty), it raises `BrainError` instead of
  downloading a remote base model, choosing OpenRouter, or making any HTTP request.
- `ChatBrain()` and `ChatBrain.from_env()` require a provider to be named explicitly. With no
  `FREEFALL_BRAIN` (or no argument) they raise `BrainError`; they never default to OpenRouter.
- Automatic escalation from the default `auto` path is the user's explicit choice
  (`runtime/cloud.py`), in this order:
  - `FREEFALL_CLOUD` when it is set (`1`, `true`, `yes`, `on`, `auto` enable; `0`, `false`, `no`,
    `off` disable);
  - otherwise the saved menu choice in the settings file ("Automatic" is `"cloud": true`, "Only
    on this Mac" is `"cloud": false`);
  - otherwise, if the user never chose, naming an account in the settings file or
    `FREEFALL_PLANNER` counts as consent; when the account is `auto`, a key stored for it in
    Freefall's keychain entry is required, and the Mac app requires an explicit account choice.
    Automatic escalation also requires the trained local selector installed. Without that
    consent the service stays local.
- Which planner is asked is the user's account choice (`runtime/providers/`, `runtime/cloud.py`:
  `"account"` in the settings file, or `FREEFALL_PLANNER`): `key` (OpenRouter API key), `gemini`
  (Gemini API key), `vercel` (Vercel AI Gateway key), `claude` or `chatgpt` (the `claude` or
  `codex` program the user is already signed in to with their subscription), `none`, or `auto`.
  `auto` takes the first usable of key, Claude and ChatGPT, and only when cloud use is on as
  described above. A named account is never silently replaced by another; an optional backup
  account selected in Advanced options may retry once before the first action after a quota or
  rate-limit failure, except for pictures, custom system instructions, ongoing conversations, or
  any retry that would expose more window content. Subscription models are pinned in
  `data/planners.yaml`; supported API and gateway models and routing are defined in
  `runtime/planner.py` and `runtime/intelligence/policy.py`. See [INTELLIGENCE.md](INTELLIGENCE.md).
- For a subscription, Freefall runs the installed program unmodified, as the user would from a
  terminal, in an empty temporary folder, with tools disabled or sandboxed read-only, no saved
  session and none of the user's settings. It receives text only, never a picture. Freefall itself
  never reads or copies the program's credential files or settings, never logs in for the user, and
  never opens those files. What the program is shown is the same text request as for an API planner,
  under the same rules, and it goes to the provider of that subscription (Anthropic or OpenAI)
  instead of the API gateway. It only plans, and every proposed action still passes the local safety
  gate.
- API keys are kept in the login keychain (`runtime/secrets.py`, `python -m runtime.secrets`), never
  in a project file: service `freefall`, accounts `OPENROUTER_API_KEY`, `GEMINI_API_KEY` and
  `AI_GATEWAY_API_KEY`. `secrets.get` reads a key from the environment first, then the login
  keychain; a key that is only in the shell is not consent and does not enable cloud use. In the CLI
  path, storing it in Freefall's keychain entry enables cloud use under the `auto` account until the
  user picks "Only on this Mac" or disables cloud use. Naming an account in the settings file or
  `FREEFALL_PLANNER` is also consent, as described above.

## What can leave, and only for what the local model could not do

When the planner is enabled (see above), each request is text, plus a picture of the screen only
when looking is on (see "Looking at the screen"), which is off as shipped, `cloud_sees` is
`content`, and the selected planner accepts pictures. The API and gateway planners do; the
subscription CLI planners are text-only, and a local planner never receives a picture. The
`cloud_sees` setting in `data/fast.yaml` controls how much of the window is described, and this
section says what each value sends. In `cloud_sees: controls`, no picture is sent even if looking is
enabled.

**Always, with either value:**

- the command transcript and its language;
- the front app's name and, for a non-private page, its address;
- what was already executed for that command: action lines and their outcomes, with their arguments
  (typed text, opened paths and URLs, questions) as the runtime built them. Planner requests do not
  use the quoted-argument log redaction described below, so these arguments leave unless hidden as a
  matching `me.yaml` value of four or more characters or a spoken password. A successful `copy`
  result is never included for the cloud path, and a `drag` effect is omitted in
  `cloud_sees: controls` mode;
- for a **private** page or app (banks, government and tax sites, mail, messages, password managers,
  terminals: `private: true` in `data/sites.yaml`, `private_host_suffixes` and `private_bundles` in
  `data/fast.yaml`, plus apps and sites added in settings): **no content**. The planner receives at
  most the app's name and a notice that the place is private; its window title, address, elements,
  visible text and notes stay on the Mac, and `read` returns no page text there. The local selector
  can still work there; when it cannot finish, the agent says so and does nothing.

**`cloud_sees: content` (the default).** For a place that is not private the planner is shown what
a person looking at the window would need in order to act in it:

- the window's title and, for a page, its address;
- up to 220 listed elements with their names: buttons, links, fields, rows and cells (a file name, a
  result's title), which row is selected, what a text field holds (never a secure field), and for a
  link that leaves the site, the host it goes to. Labels found by local OCR (`runtime/vision.py`)
  join this list like other element labels;
- up to 25 pieces of the visible text;
- the app's menu items (up to 120; when a page with 10 or more web elements is in front, only the
  first 40 with a shortcut);
- when the planner asks for it with `read`, up to 12,000 characters of the page's text, as a note
  for that request.

This is what makes "go to my profile", "copy the first paragraph into a document" or a question
about a page possible: a planner that cannot see the names on the screen cannot do them. It also
means that on a non-private site or app, what is on that screen is sent to the planner's provider
while a request is being worked on. Add apps and sites that should never be shown to the private
lists above.

**`cloud_sees: controls`.** The element list goes in its private serialization
(`Snapshot.serialize(private=True)`): ids, kinds, shortcut, focused, checked and disabled flags;
safe control labels such as text fields and check boxes; and menu-bar items that have a shortcut.
Content-bearing labels (links, buttons, rows, cells, icons, columns, tables, outlines, lists,
browsers and grids, open context-menu items, and any label derived from child text) are omitted,
along with window title, visible texts, text-field values and OCR elements read from pixels. The
page's address is still given, but `read` returns no page text: the planner is told that content
is not available to it in controls mode, and no picture is sent. The command transcript, app name
and prior action lines are still sent as described above; this mode does not redact action
history or its arguments. Tasks that need the names on the screen, or page text from `read`, do
not work with this value.

**Looking at the screen (off as shipped).** The shipped `data/fast.yaml` default is
`look.enabled: false`; the runtime reads the saved app setting and `FREEFALL_LOOK`, with
`FREEFALL_LOOK=1` turning looking on for one run and any other value turning it off for that run
(the environment overrides the saved setting). In `content` mode, a cloud planner that accepts
pictures (the API and gateway planners, not the subscription CLI programs) may be given one picture
for a turn that cannot work from names: when what is in front has no names in it (the drawing
surface of a page, or a window that says almost nothing about itself), or when the planner asks for
it with the `look` line. The picture is cropped to the page's drawing surface or the whole window in
front, scaled to one pixel per point, and marked with rulers and a faint grid; it is not blurred or
redacted inside. It goes to the same provider as the rest of the request, only for the turns that
need it, and at most 16 pictures per request (a lower `long_task.pictures` value can reduce that
cap). Capture is refused for the private lists above, when the screen has a credential control, a
card-like number or a sensitive phrase (including text visible only in the pixels), or when the
exact app, window or document changes before sending; it is checked again against a fresh read
before it is sent. A local planner and `cloud_sees: controls` never receive a picture. A click or
drag on a picture point has no control name to judge by, so the safety rules judge the words read on
this Mac at that point (for a drag, at the destination). Unreadable or unnamed targets are refused
or ask before acting, and after a yes the point is read again before the action is carried out.

**Never sent, with either value:** audio, the pixels of the screen, the value of a secure field,
credentials, and content from a private place. The only picture of the screen that can leave is the
one described under "Looking at the screen", when looking is on in `content` mode and the planner
accepts pictures. The confirmation gate and every execution stay local. Planner usage records hold
timings, tokens, model/provider and cost, never payloads: the app records usage in `usage.sqlite3`,
and direct HTTP planner runs append `logs/usage.jsonl`.

## What you own: `me.yaml` and a spoken password

- `me.yaml` is a small file you write yourself, one flat `key: value` per line (`name`, `email`,
  `username`, `phone`, `birthday`, `city`...), at
  `~/Library/Application Support/Freefall/me.yaml`. `FREEFALL_ME` points somewhere else;
  `data/eval/me.example.yaml` is an invented one to copy. It is read on this Mac and never
  uploaded.
- Freefall fills it in for you: a plan writes `type #5 "{me.email}"` and the executor types the
  value on this Mac just before the keys go in. `{me.key}` names your data and `{secret.N}` names
  a password you said out loud in that request. A value with no placeholder listed is never
  guessed.
- A password you say out loud is masked as soon as it is transcribed: every rule, model, report
  and log sees `{secret.1}`, not the password. It is typed only into a password field (the usual
  confirmation for a password field still applies) and nowhere else.
- The honest limit: a window or page is read like the rest of the page. When it goes to a cloud
  planner it passes through the same hiding, so a matching `me.yaml` value of four or more
  characters (or a password said in the same request) that the page shows leaves as its placeholder,
  not as the value; matching ignores case for email and username. Values shorter than four
  characters are not hidden, and a page that shows something of yours that is not in `me.yaml` is
  still page text and is sent as such; that is why banks, mail and other private places are excluded
  whole.

## Logs and local data

Default logs keep metadata, timings, action verbs, element ids and kinds, and app names, not
transcripts, generated text, action details, target labels or quoted action arguments:

- `logs/session.jsonl` keeps timings, statuses, action verbs and targets (element ids and kinds),
  app names and outcomes. The transcript, generated text, `answer`, action `detail`, field values
  and target `label` are omitted; quoted action arguments (typed text, opened paths/URLs,
  questions) are replaced with `"…"`, and `repeated` / `error` are redacted the same way. Only
  quoted text is masked: action verbs, element ids, app names and unquoted arguments such as `key`
  combinations stay. This applies before anything is written or sent to the log callback.
- `logs/decisions.jsonl` keeps one decision per clause: intent, word count, confidence, route,
  private flag, front bundle id and only `verb:status` entries. It does not keep labels or words.
- `logs/usage.jsonl` is written by direct HTTP planner runs and keeps provider/model/language,
  timings, tokens and cost; no prompts or output. The app records its own metadata in
  `usage.sqlite3` (below).
- `FREEFALL_LOG=full` is the only way to keep the words and target labels (transcript, quoted
  arguments, details, generated text and element labels) in session logs; it is off by default.
  `FREEFALL_TRACE=<folder>` is a development-only option for HTTP planner runs that writes each
  turn's user-message text and full response to that folder; a picture is recorded only as
  `[a picture is attached]`. It is off unless set and is not used by subscription CLI planners.
- Retention is bounded by size: session and decision logs rotate to `.1`, `.2`, ... when a file
  exceeds `FREEFALL_LOG_MAX_BYTES` (default 2,000,000 bytes), keeping `FREEFALL_LOG_BACKUPS`
  backups (default 3). Cloud call records in session logs add provider/model, route, timings, tokens
  and cost only.

Models, weights, adapters and preferences live locally under `~/Library/Application Support/Freefall/`
and `models/`. Local stores that hold anything derived from requests are:

- `memory.json` (`runtime/memory.py`): only taught aliases and their destination lines, counts and
  dates; no transcripts.
- `plans.json` (`runtime/plancache.py`): up to 300 successful fixed plans for 30 days, with
  normalized request, place, language, app id, URL and replayable action lines. Plans that type,
  paste, copy, name an element or point, drag or fail, requests with `@` or six or more
  consecutive digits, and private places are never kept.
- `usage.sqlite3` (`runtime/metrics/`): event identifiers, timestamps, counts, durations, outcomes,
  costs and routing outcomes; it excludes audio, transcripts, window content, images and
  credentials. Usage history can be paused, exported as aggregate CSV or cleared in Settings >
  Usage & metrics; `intelligence.json` holds non-secret policy preferences. See
  [INTELLIGENCE.md](INTELLIGENCE.md).
- Optional local lessons (`lessons.json`, off by default) keep only a failure code, language and
  date, up to 200 entries, to build synthetic regression tasks. See [LESSONS.md](LESSONS.md).

Evaluation recordings stay on the Mac and out of git. Future work, not part of this default: an
encrypted local black box and opt-in memory answering "where did I see that".

## Training export boundary

`python -m training.public` is the only copy of training data meant to leave the Mac, and it is
off by default for user data:

- only approved public fixtures are kept: screens explicitly marked `public` or `approved`, or
  public HTML-derived pages (`html: true` with a `url`). Local captures of the user's apps and
  browsing are excluded by default;
- blocked apps, all rows and cells (including web rows, except System Settings sidebar section
  names), menu items without a keyboard shortcut, window titles, visible texts, and any label
  containing the user's name, account, computer name, e-mail address, home path or a long number
  are removed; commands pointing at removed elements are dropped too;
- rows with private field names (`password`, `secret`, `token`, `api_key`, `transcript`, `window`,
  `texts`, `field_values`, `private`, `user_data`) are refused;
- every nested serialized field of every row and the human-review audit (covering native and web
  screens) is scanned for identifiers in memory **before** any staging or upload file is written.
  Only a clean export is written to staging, scanned again, and moved into a fresh `data/public/`
  directory replacing any previous output. On any hit nothing is written, and the previous output
  is left untouched.

## Models and third parties

Models are not in the repository: missing packs are fetched during setup or first start with their
listed size and SHA-256 checked where available, and public speech and vision models are downloaded
through their libraries during setup. Models include Parakeet TDT 0.6B v3 (CC BY 4.0),
Earlybird-29M (MIT), Moonshine Streaming Tiny Spanish (MIT), Qwen3.5-2B and Qwen3-0.6B (Apache
2.0), multilingual-e5-small (MIT), Cohere Transcribe 2 Nano (Apache 2.0), Whisper large-v3-turbo
(MIT), UI-Venus 1.5 2B (Apache 2.0) and Holo 3.1 0.8B (Apache 2.0). Vendored code is unchanged in `vendor/` with its notices preserved. See
[THIRD_PARTY.md](THIRD_PARTY.md) and [README.md](../README.md).

The only off-machine network calls are account connection and key verification when the user
chooses them, the explicit cloud planner (including its keyless connection warm-up), and fetching
missing model files during setup or first start. There is no telemetry or analytics.

## Your rights

All processing is local unless you enable a cloud planner; there is no required account or server
of ours that stores your data. You can inspect, export or delete the local files at any time;
usage history can be paused, exported as aggregate CSV or cleared in Settings > Usage & metrics,
and plan memory can be cleared from the app. For privacy questions, open an issue or contact the
repository owner.
