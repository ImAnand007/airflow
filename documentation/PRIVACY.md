# Privacy

By default, **what you say, see and type stays on your computer**. The paths that can send task
content off the Mac are the optional cloud planner you consent to and, when you also turn on
looking, the screen picture described below. This page states what can leave the Mac, when, and
how to turn it off. If the code and this page disagree, the code wins and an issue should be
opened.

If the browser address is unavailable, [Browser commands](BROWSER.md) lets you opt into
sending a final request without sharing the page. The setting is off by default.

## What stays on the Mac

- Microphone audio is transcribed locally and is not sent to a planner. Window pixels stay local
  except for the optional picture described under "Looking at the screen": local OCR and the local
  pointer model (`runtime/vision.py`) run on this Mac, and looking is off by default.
- Passwords and secure fields. The contents of a secure field are not read or serialized; the
  field is listed only as a secure field so the planner can avoid it. Passwords said aloud that
  phrase-based masking recognizes are masked before they reach any rule, model, report or log
  (see below). Credential controls, card-like numbers and sensitive phrases block local OCR and
  screen capture for looking, but are not filtered out of ordinary window text in `content` mode
  (see below).
- Private apps and sites: banks, government and tax sites, mail, messaging, password managers and
  terminals (`private: true` in `data/sites.yaml`; `private_host_suffixes` and `private_bundles`
  in `data/fast.yaml`), plus any app or site added in settings (`private_apps` and `private_sites`,
  matched by bundle id or host suffix). Their content stays local even when the cloud planner is
  enabled; the planner receives at most the app name and a notice that the place is private. The
  local selector still works there, and when it cannot finish the agent says so and does nothing.
- With `--brain mlx` or `--brain local`, planner requests stay local. `--brain local` talks only
  to a local llama.cpp server on `127.0.0.1`.

The listening buffers keep audio in memory and never write it to disk. With second hearing off,
Freefall tracks the sample count without keeping a replay copy. With second hearing on, it keeps
the current utterance, including pre-roll, up to 60 seconds or 4,096 non-empty chunks. Exceeding
either limit drops the entire replay and skips the second hearing for that utterance. Primary
streaming transcription continues. Freefall releases the replay buffer at the end of the utterance.

While a command runs, Freefall keeps at most 250 chunks for later commands. The stop listener
gets each chunk first. On overflow, Freefall discards audio through the last quiet interval or
key release in the backlog. If it finds no such boundary, it discards incoming audio until the
next one. This prevents a fragment of an earlier command from becoming a new request. The
microphone has its own 250-chunk capture queue. If that queue fills, the stream stops.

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
    on this Mac" is `"cloud": false`); an explicit `"cloud": false` keeps planning local even when
    an account is named or a key is stored;
  - otherwise, if the user never chose, naming an account in the settings file or
    `FREEFALL_PLANNER` counts as consent (except `none` and unknown values); when the account is
    `auto`, `OPENROUTER_API_KEY` must be stored in Freefall's keychain entry (a key only in the
    shell environment is not enough), the terminal accepts it that way, and the Mac app requires
    an explicit account choice. Automatic escalation also requires the trained local selector
    installed. Without that consent the service stays local.
  - Changing only the account in a settings patch keeps an explicit `"cloud": false`; setting
    `account` to `none` saves `"cloud": false`.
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
  never reads, copies or opens the program's credential files or settings, and never signs in on
  its own: connecting a subscription runs the official CLI login flow only when the user asks for
  it in the Mac app. What the program is shown is the same text request as for an API planner,
  under the same rules, and it goes to the provider of that subscription (Anthropic or OpenAI)
  instead of the API gateway. It only plans, and every proposed action still passes the local safety
  gate.
- API keys are kept in the login keychain (`runtime/secrets.py`, `python -m runtime.secrets`), never
  in a project file: service `freefall`, accounts `OPENROUTER_API_KEY`, `GEMINI_API_KEY` and
  `AI_GATEWAY_API_KEY`. `secrets.get` reads a key from the environment first, then the login
  keychain; a key that is only in the shell is not consent and does not enable cloud use. In the CLI
  path, storing `OPENROUTER_API_KEY` in Freefall's keychain entry enables cloud use under the `auto`
  account unless the user has saved an explicit cloud choice (such as `"cloud": false`, "Only on
  this Mac"); storing a Gemini or Vercel key is not consent by itself. Naming an account in the
  settings file or `FREEFALL_PLANNER` is also consent when no cloud choice is saved, as described
  above.

## What can leave, and when

[Gemini Live text planning](LIVE_PLANNING.md) requires a separate opt-in. Freefall sends permitted
text over an encrypted WebSocket to the Gemini Live Interactions API. A request to use a tool can
propose one action. The next permitted observation goes back over the same connection. The
connection closes when the command ends or crosses a privacy boundary. This option sends no
recordings, camera frames or screenshots, even when image sharing is enabled elsewhere.

When the planner is enabled by consent (see above), each request is text. A picture of the screen
is included only when looking is on (see "Looking at the screen"; off by default), `cloud_sees` is
`content`, and the selected planner is a vision-capable API or gateway planner (`key`, `gemini`, or
`vercel`). The subscription CLI planners (`claude` and `chatgpt`) are text-only, and a local
planner never receives a picture. The `cloud_sees` setting in `data/fast.yaml` controls how much of
the window is described, and this section says what each value sends. In `cloud_sees: controls`, no
picture is sent even if looking is enabled. With cloud planning enabled, looking on and
`cloud_sees: content`, a supported vision-capable API or gateway planner can also receive an
unredacted picture and the current partial transcript while you are still speaking, before the
final command is known; cancelling, replacing or not using the command later does not retract what
was sent (see "Looking at the screen").

**Always, with either value:**

- the command transcript and its language;
- the front app's name and, for a non-private page, its address;
- on a **long task** only, when the action history exceeds 80 lines the planner is shown the first
  6 and last 74 lines of an 80-line window, with a marker saying how many earlier actions are not
  shown; requests that are not long tasks send their full action history (reduced as described
  under each `cloud_sees` value);
- for a **private** page or app (banks, government and tax sites, mail, messages, password managers,
  terminals: `private: true` in `data/sites.yaml`, `private_host_suffixes` and `private_bundles` in
  `data/fast.yaml`, plus apps and sites added in settings): **no content of that place**. The
  planner receives at most the app's name and a notice that the place is private. Its window title,
  address, elements, visible text and notes stay on the Mac, and `read` returns no page text there.
  While that place is in front, prior action lines are dropped and only exact runtime hints (such
  as a wait or read notice) remain; those leading lines stay hidden if the task later leaves the
  private place. The local selector can still work there; when it cannot finish, the agent says so
  and does nothing.

**`cloud_sees: content` (the default).** For a place that is not private the planner is shown what
a person looking at the window would need in order to act in it:

- what was already executed for that command, as action lines with their outcomes and arguments
  (typed text, opened paths and URLs, questions) as the runtime built them. Planner requests do not
  use the quoted-argument log redaction described below, so these arguments leave unless hidden as
  a matching `me.yaml` value of four or more characters or a recognized spoken password. A
  successful `copy` result is never included for the cloud path. On a long task, the 80-line window
  above applies;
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
while a request is being worked on. Card-like numbers and sensitive phrases are not removed from
this text; they block local OCR and screen capture for looking instead. Add apps and sites that
should never be shown to the private lists above.

**`cloud_sees: controls`.** The element list goes in its private serialization
(`Snapshot.serialize(private=True)`): ids, kinds, shortcut, focused, checked and disabled flags;
safe control labels such as text fields and check boxes; and menu-bar items that have a shortcut.
Content-bearing labels (links, buttons, rows, cells, icons, columns, tables, outlines, lists,
browsers and grids, open context-menu items, and any label derived from child text) are omitted,
along with window title, visible texts, text-field values and OCR elements read from pixels. The
page's address is still given, but `read` returns no page text: the planner is told that content
is not available to it in controls mode, and no picture is sent. The command transcript and app
name are still sent as described above. Prior action history is reduced to action verbs with
element ids (for a drag, both ids) and only exact runtime hints such as waits and read or look
notices; malformed or unrecognized lines are dropped, and arguments (typed text, paths, URLs, keys,
questions), outcomes and drag effects are not sent. Tasks that need the names on the screen, or
page text from `read`, do not work with this value.

**Looking at the screen (off by default).** The `data/fast.yaml` default is `look.enabled: false`;
the runtime reads the saved app setting and `FREEFALL_LOOK`, with `FREEFALL_LOOK=1` turning
looking on for one run and any other value turning it off for that run (the environment overrides
the saved setting). A picture can leave only when cloud planning is enabled by consent, looking is
on, `cloud_sees` is `content`, and the selected planner is a vision-capable API or gateway planner
(`key`, `gemini`, or `vercel`); the subscription CLI planners (`claude` and `chatgpt`) are
text-only and never receive one. In that case the planner may be given one picture for a turn that
cannot work from names: when what is in front has no names in it (the drawing surface of a page,
or a window that says almost nothing about itself), when the planner asks for it with the `look`
line, or on the turn after a click or drag on a pictured point. The picture is cropped to the
page's drawing surface or the whole window in front, scaled to one pixel per point, and marked
with rulers and a faint grid; it is not blurred or redacted inside. It goes to the same provider as the rest of the request, only for the turns that
need it, and at most 16 pictures per request (a lower `long_task.pictures` value can reduce that
cap). Capture is refused for the private lists above, when the screen has a credential control, a
card-like number or a sensitive phrase (including text visible only in the pixels), or when the
exact app, window or document changes before sending; it is checked again against a fresh read
before it is sent. A local planner and `cloud_sees: controls` never receive a picture. A click or
drag on a picture point has no control name to judge by, so the safety rules judge the words read on
this Mac at that point (for a drag, at the destination). Unreadable or unnamed points ask before
acting, and ambiguous or out-of-window points are refused; after a yes the point is read again
before the action is carried out.

**While you are still speaking.** A sight draft (`draft.sight`, on in `data/fast.yaml`) can send
one such picture and the current partial transcript while you are still speaking, before the final
command is known. It requires cloud planning enabled by consent, looking on, `cloud_sees: content`,
a non-private front, a vision-capable API or gateway planner (`key`, `gemini`, or `vercel`), and an
unchanged picture that passes the sensitive-content checks above; subscription CLI planners remain
text-only. The picture is sent unredacted. A draft request is an ordinary outbound request:
cancelling, replacing or not using the command later does not retract what was already sent, and
the final transcript can send another request. Secret masking is phrase-based, so it cannot cover a
value spoken before you identify its type, including in the partial transcript.

**Never sent, with either value:** microphone audio, the value of a secure field, passwords said
aloud that phrase-based masking recognizes (masked as placeholders; see below), and the content of
a private place. Screen pixels leave only as the pictures described under "Looking at the screen"
(including during a sight draft while you are still speaking), when cloud planning is enabled by
consent, looking is on, `cloud_sees` is `content`, and the planner is a vision-capable API or
gateway planner; subscription CLI planners are text-only. The confirmation gate and every
execution stay local. Planner usage records hold timings, tokens, model/provider and cost, never
payloads: the app records usage in `usage.sqlite3`, and direct HTTP planner runs append
`logs/usage.jsonl`.

## What you own: `me.yaml` and a spoken password

- `me.yaml` is a small file you write yourself, one flat `key: value` per line (`name`, `email`,
  `username`, `phone`, `birthday`, `city`...), at
  `~/Library/Application Support/Freefall/me.yaml`. `FREEFALL_ME` points somewhere else;
  `data/eval/me.example.yaml` is an invented one to copy. It is read on this Mac and never
  uploaded.
- Freefall fills it in for you: a plan writes `type #5 "{me.email}"` and the executor types the
  value on this Mac just before the keys go in. `{me.key}` names your data and `{secret.N}` names
  a recognized password you said out loud in that request. A value with no placeholder listed is
  never guessed.
- A password you say out loud that phrase-based masking recognizes is masked as soon as it is
  transcribed: every rule, model, report and log sees `{secret.1}`, not the password. It is typed
  only into a password field (the usual confirmation for a password field still applies) and
  nowhere else. Masking is phrase-based: it cannot cover a value spoken before you identify its
  type, including in a partial transcript sent while you are still speaking.
- The honest limit: a window or page is read like the rest of the page. When it goes to a cloud
  planner it passes through the same hiding, so a matching `me.yaml` value of four or more
  characters (or a recognized spoken password from the same request) that the page shows leaves
  as its placeholder, not as the value; matching ignores case for email and username. Values
  shorter than four characters are not hidden, and a page that shows something of yours that is
  not in `me.yaml` is still page text and is sent as such; that is why banks, mail and other private
  places are excluded whole.

## Logs and local data

Runtime JSONL logs (`session.jsonl`, `decisions.jsonl` and `usage.jsonl`) are written by
`runtime/privatelog.py` with owner-only file mode `0600`. New directories created by that writer
have mode `0700`; existing directory modes are left as they are. Existing log files are tightened
to `0600`, and the writer refuses a symlink, hard link, FIFO or file owned by another user. Write
failures are ignored without printing or writing the payload. `usage.sqlite3` and its directory
are restricted to owner-only modes (`0600` and `0700`). `FREEFALL_TRACE` files are created `0600`
with a fresh opaque ID and do not overwrite existing files or follow symlinks.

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
  `usage.sqlite3` (below). `FREEFALL_LOGS` changes the folder for these runtime JSONL logs.
- `FREEFALL_LOG=full` is the only way to keep the words and target labels (transcript, quoted
  arguments, details, generated text and element labels) in session logs; it is off by default and
  writes to the same owner-only log files.
- `FREEFALL_TRACE=<folder>` is off unless set. It is a development and debugging option for HTTP
  planner runs (including the local server); subscription CLI planners do not use it. It writes
  each turn's user-message text and full response to that folder, with a picture recorded only as
  `[a picture is attached]`. The request text can contain the transcript, screen text, action
  history and notes, and the response is the planner's full text, so treat the folder as sensitive.
  Trace files are not rotated automatically.
- Retention is bounded by size: `session.jsonl`, `decisions.jsonl` and `usage.jsonl` rotate to
  `.1`, `.2`, ... when a file exceeds `FREEFALL_LOG_MAX_BYTES` (default 2,000,000 bytes), keeping
  `FREEFALL_LOG_BACKUPS` backups (default 3). Cloud call records in session logs add
  provider/model, route, timings, tokens and cost only.

Models, weights, adapters and preferences live locally under `~/Library/Application Support/Freefall/`
and `models/`. Local stores that hold anything derived from requests are:

- `memory.json` (`runtime/memory.py`): only taught aliases and their destination lines, counts and
  dates; no transcripts.
- `plans.json` (`runtime/plancache.py`): up to 300 successful fixed plans for 30 days, with
  normalized request, place, language, app id, URL and replayable action lines. Plans that type,
  paste, copy, name an element or point, drag or fail, requests with `@` or six or more
  consecutive digits, and private places are never kept.
- `usage.sqlite3` (`runtime/metrics/`): event kind, provider and model, timestamps, counts
  (including actions and pictures sent), durations, token counts, outcomes, costs and route
  outcomes; it excludes audio, transcripts, window content, image content and credentials. Usage
  history can be paused, exported as aggregate CSV or cleared in Settings > Usage & metrics;
  `intelligence.json` holds non-secret policy preferences. See [INTELLIGENCE.md](INTELLIGENCE.md).
- Optional local lessons (`lessons.json`, off by default) keep only a failure code, language and
  date, up to 200 entries, to build synthetic regression tasks. See [LESSONS.md](LESSONS.md).

Evaluation recordings stay on the Mac and out of git.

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

## Network activity and third parties

Models are not in the repository: missing packs are fetched during setup or first start with their
listed size and SHA-256 checked where available, and public speech and vision models are downloaded
through their libraries during setup. Models include Parakeet TDT 0.6B v3 (CC BY 4.0),
Earlybird-29M (MIT), Moonshine Streaming Tiny Spanish (MIT), Qwen3.5-2B and Qwen3-0.6B (Apache
2.0), multilingual-e5-small (MIT), Cohere Transcribe 2 Nano (Apache 2.0), Whisper large-v3-turbo
(MIT), UI-Venus 1.5 2B (Apache 2.0) and Holo 3.1 0.8B (Apache 2.0). Vendored code is unchanged in `vendor/` with its notices preserved. See
[THIRD_PARTY.md](THIRD_PARTY.md) and [README.md](../README.md).

Freefall does not include telemetry or analytics. Its own network paths are account connection and
key verification when the user chooses them, the explicit cloud planner (including its keyless
connection warm-up), and fetching missing model files during setup or first start. Subscription
planners run the provider's own program, which makes its own network requests under its terms.
Opening a browser or app, or running setup scripts, can also use the network. Passing `--offline`
to `tools/checks/dev_launch.py` adds the Hugging Face offline variables, `FREEFALL_MODELS_OFFLINE=1`
and `FREEFALL_CLOUD=0` only to the launched child environment: model hub and project pack
downloads are disabled, missing required packs fail closed, and cloud planning stays local.
Existing local packs are still used. It is not process network isolation, a firewall or OS-level
network isolation. The `runtime` command has no `--offline` switch.

## Your rights

Processing is local unless you enable cloud planning; there is no required account or server of
ours that stores your data. You can inspect, export or delete the local files at any time;
usage history can be paused, exported as aggregate CSV or cleared in Settings > Usage & metrics,
and plan memory can be cleared from the app. For privacy questions, open an issue or contact the
repository owner.
