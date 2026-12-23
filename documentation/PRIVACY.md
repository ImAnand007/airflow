# Privacy

By default, **what you say, see and type stays on your computer**. The paths that can send task
content off the Mac are the optional cloud planner you consent to, the picture of the screen it is
given (looking is on by default), and the opt-in live conversation, which streams audio to its
provider. This page states what can leave the Mac, when, and how to turn it off. If the code and
this page disagree, the code wins and an issue should be opened.

## What stays on the Mac

- Microphone audio is transcribed locally and is not sent to a planner. Window pixels stay local
  except for the picture described under "Looking at the screen" (looking is on by default) and the
  opt-in live conversation: local OCR and the local pointer model (`runtime/vision.py`) run on this
  Mac.
- Passwords and secure fields. The contents of a secure field are not read or serialized; the
  field is listed only as a secure field so the planner can avoid it. Passwords said aloud that
  phrase-based masking recognizes are masked before they reach any rule, model, report or log
  (see below). Protected fields, card-like numbers and sensitive phrases block local OCR; they no
  longer block a screen capture or a picture while `look.strict` is false (see "Looking at the
  screen"), and they are not filtered out of ordinary window text in `content` mode (see below).
- A saved document stays on the Mac. A `save "path"` line writes only inside the user's home folder
  (anything else fails), and saving over an existing file is classified locally as an overwrite
  before the app's own panel is answered. The path is named by the request, so it is the planner
  that chose it; the file's contents leave only if a later request reads them.
- With `--brain mlx` or `--brain local`, planner requests stay local. `--brain local` talks only
  to a local llama.cpp server on `127.0.0.1`.

The listening buffers keep audio in memory and never write it to disk. With second hearing off,
Airflow tracks the sample count without keeping a replay copy. With second hearing on, it keeps
the current utterance, including pre-roll, up to 60 seconds or 4,096 non-empty chunks. Exceeding
either limit drops the entire replay and skips the second hearing for that utterance. Primary
streaming transcription continues. Airflow releases the replay buffer at the end of the utterance.

While a command runs, Airflow keeps at most 250 chunks for later commands. The stop listener gets
each chunk first and what it hears is dropped, except a press of the key to talk still held when the
long phase ends, which is heard whole as the next command. On overflow, Airflow discards audio
through the last quiet interval or key release in the backlog. If it finds no such boundary, it
discards incoming audio until the next one. This prevents a fragment of an earlier command from
becoming a new request. The microphone has its own 250-chunk capture queue. If that queue fills, the
stream stops.

## Fail closed local by default

- `action.make()` and the default runtime path use the local MLX selector. If the trained
  weights are missing (`models/selector` is absent or empty), the rules decide alone
  (`action/ruled.py`): nothing is downloaded in its place, no provider is chosen and no HTTP request
  is made. More requests are then left to the planner, only with the consent below. Named with
  `--brain mlx`, a missing selector raises `BrainError`.
- `ChatBrain()` and `ChatBrain.from_env()` require a provider to be named explicitly. With no
  `AIRFLOW_BRAIN` (or no argument) they raise `BrainError`; they never default to OpenRouter.
- Automatic escalation from the default `auto` path is the user's explicit choice
  (`runtime/cloud.py`), in this order:
  - `AIRFLOW_CLOUD` when it is set (`1`, `true`, `yes`, `on`, `auto` enable; `0`, `false`, `no`,
    `off` disable);
  - otherwise the saved choice in the settings file (`"cloud": true` or `"cloud": false`; the Python
    menu bar app names them "Automatic" and "Only on this Mac", and in the Mac app choosing a
    provider turns it on and disconnecting the one in use turns it off); an explicit `"cloud":
    false` keeps planning local even when an account is named or a key is stored;
  - otherwise, if the user never chose, naming an account in the settings file or
    `AIRFLOW_PLANNER` counts as consent (except `none` and unknown values); when the account is
    `auto`, `OPENROUTER_API_KEY` must be stored in Airflow's keychain entry (a key only in the
    shell environment is not enough), the terminal accepts it that way, and the Mac app requires
    an explicit account choice. Without that consent the service stays local, with or without the
    trained local selector. A command typed with `--text` follows the same rule; a dry run asks no
    provider.
  - Changing only the account in a settings patch keeps an explicit `"cloud": false`; setting
    `account` to `none` saves `"cloud": false`.
- Which planner is asked is the user's account choice (`runtime/providers/`, `runtime/cloud.py`:
  `"account"` in the settings file, or `AIRFLOW_PLANNER`). `data/providers.yaml` is the single list
  of vendors; an account names one of them, or a `vendor:model` spec. `key` is the account name for
  OpenRouter, `gemini` and `vercel` are API keys, and `claude` or `chatgpt` run the `claude` or
  `codex` program the user is already signed in to with their subscription; `none` and `auto` are
  specials. `auto` takes the first usable of key, Claude and ChatGPT, and only when cloud use is on
  as described above. A named account is never silently replaced by another; an optional backup
  account selected in Settings > Account and model may retry once before the first action after a quota or
  rate-limit failure, except for pictures, custom system instructions, ongoing conversations, or
  any retry that would expose more window content. The model picker reads
  `data/model_menu.json` locally and can discover a vendor's own model list. Subscription defaults
  live in `data/planners.yaml`. Only the selected primary receives a model override. See
  [Intelligence](INTELLIGENCE.md).
- For a subscription, Airflow runs the installed program unmodified, as the user would from a
  terminal, in an empty temporary folder, with tools disabled or sandboxed read-only, no saved
  session and none of the user's settings. It receives text only, never a picture. Airflow itself
  never reads, copies or opens the program's credential files or settings, and never signs in on
  its own: connecting a subscription runs the official CLI login flow only when the user asks for
  it in the Mac app. What the program is shown is the same text request as for an API planner,
  under the same rules, and it goes to the provider of that subscription (Anthropic or OpenAI)
  instead of the API gateway. It only plans, and every proposed action still passes the local safety
  gate.
- API keys are kept in the login keychain (`runtime/secrets.py`, `python -m runtime.secrets`), never
  in a project file: service `airflow`, account names are the `key_env` variables in
  `data/providers.yaml` (`OPENROUTER_API_KEY`, `GEMINI_API_KEY`, `AI_GATEWAY_API_KEY` and the rest).
  `secrets.get` reads a key from the environment first, then the login keychain; a key that is only
  in the shell is not consent and does not enable cloud use. In the CLI path, storing
  `OPENROUTER_API_KEY` in Airflow's keychain entry enables cloud use under the `auto` account
  unless the user has saved an explicit cloud choice (such as `"cloud": false`);
  a stored key for another vendor is not consent by itself. Naming an account in the settings file
  or `AIRFLOW_PLANNER` is also consent when no cloud choice is saved, as described above.

## What can leave, and when

[Gemini Live text planning](LIVE_PLANNING.md) requires a separate opt-in. Airflow sends permitted
text over an encrypted WebSocket to the Gemini Live Interactions API. A request to use a tool can
propose one action. The next permitted observation goes back over the same connection. The
connection closes when the command ends. This option sends no
recordings, camera frames or screenshots, even when image sharing is enabled elsewhere.

**A live conversation** (`conversation`: `gemini` or `openai`) is a separate opt-in session. While
it is on, Airflow streams the microphone audio to that provider (Gemini Live or the OpenAI
Realtime API) and follows the turn as it happens. While its `look_always` setting is on (the
default) it sends the provider pictures of the front window, governed by `look.strict` (the
sensitive-content and pixel checks). It also sends the short answers its tools
return about the screen (a found reference, or a yes or no). A long task it delegates is handed to
the consented cloud planner on a worker thread, with that planner's own request and its own egress
rules, while the conversation keeps talking. The provider's spoken reply plays on
the Mac. Its tool calls and any delegated long task run as untrusted callers, so they cannot add,
edit, forget or clear saved facts or taught aliases. Both backends are implemented and unit tested
with fakes; live verification against the services is pending. The normal turn-based planner is a
separate path and never receives audio.

The local MCP server (`python -m runtime.mcp`, [MCP.md](MCP.md)) exchanges JSON-RPC over standard
input and output with the connected client. It returns front-screen text and, when requested and
allowed, a picture under the same picture checks as above, and runs actions, tasks and judge
questions through the same executor and local safety rules. MCP callers run untrusted and cannot
add, edit, forget or clear saved facts or taught aliases. The server keeps at most 100 task records
(identifier, request text, status and short result) in memory only and does not write the request
text or result to disk.

When the planner is enabled by consent (see above), each request is text. A picture of the screen
is included when looking is on (see "Looking at the screen"; on by default), `cloud_sees` is
`content`, and the selected planner is a vision-capable API or gateway planner. The subscription
CLI planners (`claude` and `chatgpt`) are text-only. A planner on a server of this Mac can be given the picture
too when its model reads one, and that picture does not leave the Mac.

Within one request the planner can write notes for its own later turns, 12 at most and up to 300
characters each. A note can quote what a window showed. It goes back to the planner on every later
turn of that request and ends with it. With **Model** on **Automatic**, the turns of one request can
go to different models of the account you chose. The captures that steer, place and aim are read on
the Mac and are not sent.

The `cloud_sees` setting in `data/fast.yaml` controls how much of the window is described, and this
section says what each value sends. In `cloud_sees: controls`, no picture is sent even if looking is
enabled. With cloud planning enabled, looking on and `cloud_sees: content`, a supported
vision-capable API or gateway planner can also receive an unredacted picture and the current partial
transcript while you are still speaking, before the final command is known; cancelling, replacing or
not using the command later does not retract what was sent (see "Looking at the screen").

**Always, with either value:**

- the command transcript and its language;
- the front app's name and, for a page, its address;
- on a **long task** only, when the action history exceeds 80 lines the planner is shown the first
  6 and last 74 lines of an 80-line window, with a marker saying how many earlier actions are not
  shown; requests that are not long tasks send their full action history (reduced as described
  under each `cloud_sees` value);
- on a request that follows others in the same app, window and page, up to four of those requests
  from the last three minutes, each cut to 160 characters, with the action lines that ran (reduced
  like the history under `controls`), so a follow-up can be understood (`runtime/recent.py`). They
  are kept in memory only.

**`cloud_sees: content` (the default).** The planner is shown what a person looking at the window
would need in order to act in it:

- what was already executed for that command, as action lines with their outcomes and arguments
  (typed text, opened paths and URLs, questions) as the runtime built them. Planner requests do not
  use the quoted-argument log redaction described below, so these arguments leave unless hidden as
  a matching `me.yaml` value of four or more characters or a recognized spoken password. A
  successful action's detail goes too, cut to 80 characters and hidden the same way: a successful
  `copy` carries the first words of what it took, and a save reports the path it wrote, which the
  request named itself. On a long task, the 80-line window above applies;
- the window's title and, for a page, its address;
- up to 220 listed elements with their names: buttons, links, fields, rows and cells (a file name, a
  result's title), which row is selected, what a text field holds (never a secure field), and for a
  link that leaves the site, the host it goes to. Labels found by local OCR (`runtime/vision.py`)
  join this list like other element labels;
- up to 25 pieces of the visible text, and up to 200 characters of what the last steps wrote in a part of
  the page that is scrolled out of view;
- the app's menu items (up to 120; when a page is in front, or a browser with none, only the
  first 40 with a shortcut), and always the items the request names. In a browser that can be the title of a
  visited page in its history menu, when the request says the words of that title; the other visited titles
  stay out;
- when the request may be about files, or the app that shows files is in front, the path of the file
  or folder that the window in front shows;
- when the planner asks for it with `list_folder`, the names, sizes and dates of up to 200 files and
  folders of one of your folders, never what is in a file, and the path that a file has after it was
  renamed, moved, copied or put in the trash;
- when the planner asks for it with `read`, up to 12,000 characters of the page's text, as a note
  for that request.

This is what makes "go to my profile", "copy the first paragraph into a document" or a question
about a page possible: a planner that cannot see the names on the screen cannot do them. It also
means that what is on that screen is sent to the planner's provider while a request is being worked
on. Card-like numbers and sensitive phrases are not removed from this text; they block local OCR, and
they block a picture only while `look.strict` is true.

**`cloud_sees: controls`.** The element list goes in its controls-only serialization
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

**Looking at the screen (on by default).** The `data/fast.yaml` default is `look.enabled: true` and
`look.always: true`, so a picture of the window in front is attached to every turn of a
picture-capable planner, not only a turn with no names. The runtime reads the saved app setting and
`AIRFLOW_LOOK`, with `AIRFLOW_LOOK=1` turning looking on for one run and any other value turning
it off for that run (the environment overrides the saved setting). In the Mac app, choose **Never** under
**Settings > Screen > Pictures for the model** to send no picture at all; **Only when needed** keeps
the pictures a turn cannot do without. A picture can leave only when
cloud planning is enabled by consent, looking is on, `cloud_sees` is `content`, and the selected
planner is a vision-capable API or gateway planner; the subscription CLI planners (`claude` and
`chatgpt`) are text-only and never receive one. In that case the planner is given a picture for the
turn: when `look.always` is on every turn has one, otherwise a turn that cannot work from names (the
drawing surface of a page, or a window that says almost nothing about itself), a turn the planner
asks for with the `look` line, or the turn after a click or drag on a pictured point. The picture is
cropped to the page's drawing surface or the whole window in front, scaled to one pixel per point,
and marked with rulers and a faint grid; it is not blurred or redacted inside. It goes to the same
provider as the rest of the request, and the allowance is one picture per turn, shared with sight
drafts, up to 16 per request or a long task's own turn count. When that window moves by itself, such as a
video or a game, the picture has under it one or two smaller ones of the same window and document, taken up to
3 seconds before. When the planner asks to see a part of it larger, that part of the same capture goes under it with
all its pixels. The exact app, window and document are
verified, and a picture is checked again against a fresh read before it is sent. With
`cloud_sees: controls` no planner receives a picture.

While `look.strict` is false as shipped, the capture-level privacy gates are suspended: a read that
holds protected fields, card-like numbers or sensitive phrases no longer blocks the capture, and the
pixels are not read to look for sensitive words before sending. So an unredacted picture of such a
window can leave, and a window whose read was cut short is still pictured. Setting `look.strict: true`
restores the sensitive-content and pixel checks. A click or drag on a picture point has no control
name to judge by, so the safety rules judge the words read on this Mac at that point (for a drag, at
the destination). Direct mode rejects unreadable points. The executor refuses ambiguous and
out-of-window points and rechecks the destination before acting.

**While you are still speaking.** A sight draft (`draft.sight`, on in `data/fast.yaml`) can send
one such picture and the current partial transcript while you are still speaking, before the final
command is known. It requires cloud planning enabled by consent, looking on, `cloud_sees: content`,
a vision-capable API or gateway planner, and an unchanged picture from the
shared allowance; subscription CLI planners remain text-only, and no sight draft is made for a
request that is a task or an activity. With `draft.first_turn` (off in `data/fast.yaml`) the first
turn of a task is asked the same way, up to twice in a sentence: the partial transcript, the picture
and what an ordinary first turn carries, never from a window whose read has sensitive content. The
picture is sent unredacted. A
draft request is an ordinary outbound request: cancelling, replacing or not using the command later
does not retract what was already sent, and the final transcript can send another request. Secret
masking is phrase-based, so it cannot cover a value spoken before you identify its type, including
in the partial transcript.

**Never sent, with either value:** microphone audio (the turn-based planner; a live conversation
does send audio to its provider and says so above), the value of a secure field, and passwords said
aloud that phrase-based masking recognizes (masked as placeholders; see below). Screen pixels leave
as the pictures described under "Looking at the screen" (including during a sight draft while you are
still speaking) and, in a live conversation, to that provider. Risk classification and every
execution stay local. Planner usage records hold timings, tokens, model/provider and cost, never
payloads: the app records usage in `usage.sqlite3`, and direct HTTP planner runs append
`logs/usage.jsonl`.

**Checking the result (on by default).** With an API planner or one on a server of this Mac, and
`cloud_sees: content`, a fast model is asked whether a task is done ([JUDGE.md](JUDGE.md)). It
receives the request, up to 20 recent action lines with what each one changed on the screen, the text of the window and the turn's picture
when there is one, with the text cut to 6,000 characters. A `me.yaml` value that the window shows is
not replaced with its placeholder there. When a search opens its results, it receives the words of
the request. In always-listening mode it also receives each sentence that no rule matched, with up
to three earlier ones, to decide whether you were speaking to Airflow, so words said near the Mac
and not meant for it can leave as text. The question goes to the planner's provider, or stays on the
Mac when the planner is on it. A model of another vendor chosen as **Model that checks**
(`judge_model`) receives it instead, also when the planner is on this Mac. Turn off **Check the
result** in Settings > Screen (`judge`) to send none of this.

Saved facts stay local unless a trusted content-mode cloud planner request explicitly references
one stored key through `runtime/recall/context.py`, wired in `Session` by
`runtime/recall/delivery.py`. Such a request sends at most one matching fact, and only when cloud
planning is on, `cloud_sees: content`, the planner accepts notes, the call is trusted and not a
draft, dry run or guide-mode call, the same app stays in front, and the
command carries an unquoted, unnegated marker from `data/recall.yaml` directly attached to the
full stored key as one contiguous folded phrase. Local, controls-only, guide,
dry-run, draft and untrusted calls never receive saved facts. The note is escaped untrusted stored
data fenced in `<recall_data>...</recall_data>`, with at most one fact and 600 characters; app
scope sees app and global facts, preferring the app fact on a shared key; global scope sees only
global; missing, corrupt or unsafe storage returns nothing. When the app changes or the note is
withdrawn, any rolling conversation that received it is reset. The full memory account is in
[MEMORY.md](MEMORY.md).

## What you own: `me.yaml` and a spoken password

- `me.yaml` is a small file you write yourself, one flat `key: value` per line (`name`, `email`,
  `username`, `phone`, `birthday`, `city`...), at
  `~/Library/Application Support/Airflow/me.yaml`. `AIRFLOW_ME` points somewhere else;
  `data/eval/me.example.yaml` is an invented one to copy. It is read on this Mac and never
  uploaded.
- Airflow fills it in for you: a plan writes `type #5 "{me.email}"` and the executor types the
  value on this Mac just before the keys go in. `{me.key}` names your data and `{secret.N}` names
  a recognized password you said out loud in that request. A value with no placeholder listed is
  never guessed.
- A password you say out loud that phrase-based masking recognizes is masked as soon as it is
  transcribed: every rule, model, report and log sees `{secret.1}`, not the password. It is typed
  only into a password field and
  nowhere else. Masking is phrase-based: it cannot cover a value spoken before you identify its
  type, including in a partial transcript sent while you are still speaking.
- The honest limit: a window or page is read like the rest of the page. When it goes to a cloud
  planner it passes through the same hiding, so a matching `me.yaml` value of four or more
  characters (or a recognized spoken password from the same request) that the page shows leaves
  as its placeholder, not as the value; matching ignores case for email and username. Values
  shorter than four characters are not hidden, and a page that shows something of yours that is
  not in `me.yaml` is still page text and is sent as such.

## Logs and local data

Runtime JSONL logs (`session.jsonl`, `decisions.jsonl`, `usage.jsonl` and `failures.jsonl`) are written
by `runtime/privatelog.py` with owner-only file mode `0600`. New directories created by that writer
have mode `0700`; existing directory modes are left as they are. Existing log files are tightened
to `0600`, and the writer refuses a symlink, hard link, FIFO or file owned by another user. Write
failures are ignored without printing or writing the payload. `usage.sqlite3` and its directory
are restricted to owner-only modes (`0600` and `0700`). `AIRFLOW_TRACE` files are created `0600`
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
  front bundle id and only `verb:status` entries. It does not keep labels or words.
- `logs/usage.jsonl` is written by direct HTTP planner runs and keeps provider/model/language,
  timings, tokens and cost; no prompts or output. It is written only while usage recording is on,
  and clearing recorded metrics removes it and its rotations. The app records its own metadata in
  `usage.sqlite3` (below). `AIRFLOW_LOGS` changes the folder for these runtime JSONL logs.
- `logs/failures.jsonl` keeps one row for each fault inside Airflow that it went on after: the time, what
  was being done (an action verb or a fixed name), the kind of the error and the module and line of
  Airflow's own code it came through. The message of the error may quote the screen, so it is never kept,
  also not with `AIRFLOW_LOG=full` (`runtime/failuretrace.py`).
- `AIRFLOW_LOG=full` is the only way to keep the words and target labels (transcript, quoted
  arguments, details, generated text and element labels) in session logs; it is off by default and
  writes to the same owner-only log files.
- `AIRFLOW_TRACE=<folder>` is off unless set. It is a development and debugging option for HTTP
  planner runs (including the local server); subscription CLI planners do not use it. It writes
  each turn's user-message text and full response to that folder, with a picture recorded only as
  `[a picture is attached]`. The request text can contain the transcript, screen text, action
  history and notes, and the response is the planner's full text, so treat the folder as sensitive.
  Trace files are not rotated automatically.
- Retention is bounded by size: `session.jsonl`, `decisions.jsonl`, `usage.jsonl` and `failures.jsonl`
  rotate to `.1`, `.2`, ... when a file exceeds `AIRFLOW_LOG_MAX_BYTES` (default 2,000,000 bytes), keeping
  `AIRFLOW_LOG_BACKUPS` backups (default 3). Cloud call records in session logs add
  provider/model, route, tier, timings, tokens (cached tokens included), cost, elements sent and
  dropped, whether the picture was left out and whether the reply was cut, and no words
  (`runtime/callrecord.py`, `runtime/usage_log.py`).

Models, weights, adapters and preferences live locally under `~/Library/Application Support/Airflow/`
and `models/`. Local stores that hold anything derived from requests are:

- `memory.json` (`runtime/memory.py`): only taught aliases and their destination lines, counts and
  dates; no transcripts.
- `recall.json` (`runtime/recall/`): saved facts the user explicitly asked Airflow to remember,
  at `~/Library/Application Support/Airflow/recall.json` or `AIRFLOW_RECALL`. Each fact is a
  cleaned key and value scoped globally or to one app bundle id. Storage holds at most 200 facts
  and 512,000 bytes, with keys up to 80 characters and values up to 500 (200 for voice or typed
  commands). The file is `0600` in a `0700` folder, written atomically under `recall.json.lock`,
  and refuses links, unsafe paths, foreign owners, corrupt documents and oversized files. Writes
  refuse credentials, card-like numbers, secret placeholders, URL user info and other sensitive
  content. Voice and typed commands run locally before any planner and manage global facts only;
  write replies never echo the value. `python -m runtime.recall list|update|forget|clear` manages
  the same file: `list` prints every scope or only `--app <bundle-id>`, while `update` and `forget`
  use global by default or `--app <bundle-id>`. `forget` exits 1 when nothing matched and errors
  exit 2 without overwriting a corrupt file. `forget` drops one key in its scope, voice and typed
  clear drop global facts, and CLI `clear` drops every scope; deletion leaves aliases, app notes,
  plans, logs and task notes alone. MCP, live conversation and other
  model or external callers run untrusted and cannot add, edit, forget or clear facts or taught
  aliases; guide mode refuses changes and dry runs write nothing. See [MEMORY.md](MEMORY.md).
- `plans.json` (`runtime/plancache.py`): up to 300 successful fixed plans for 30 days, with
  normalized request, place, language, app id, URL and replayable action lines. Plans that type,
  paste, copy, name an element or point, drag or fail, and requests with `@` or six or more
  consecutive digits are never kept.
- `usage.sqlite3` (`runtime/metrics/`): event kind, provider and model, timestamps, counts
  (including actions and pictures sent), durations, token counts, outcomes, costs and route
  outcomes; it excludes audio, transcripts, window content, image content and credentials. Usage
  history can be paused, exported as aggregate CSV or cleared in Settings > Usage and metrics;
  clearing also removes `logs/usage.jsonl` and its rotations. `intelligence.json` holds non-secret
  policy preferences. See [INTELLIGENCE.md](INTELLIGENCE.md).
- Optional local lessons (`lessons.json`, off by default) keep only a failure code, language and
  date, up to 200 entries, to build synthetic regression tasks. See [LESSONS.md](LESSONS.md).
- `world.yaml` (`runtime/world/`, on by default): what Airflow learned from the tasks it carried out,
  on this Mac, owner-only and readable. A task that failed leaves which controls brought up which and
  the steps that were seen to work, under the same rules as any other, and never the wording of its
  request. It holds app names, the names of controls, key combos, the menu items that have a shortcut
  (history, recent files and window lists have none, or a numbered one, and are left out) and the
  wording of requests with the values you said taken out. Typed text, document text, addresses, file
  names and secure fields are not written to it. The name of a row or link a task went through can be
  kept in a request, when it does not look like a file, an amount, a date or personal data; the name
  of a person in such a row can therefore remain. Words of a request that Airflow could not
  tell apart as a value can remain in that wording. When a skill is learned from a task that ended
  well, its steps are sent once to the planner account you already use, to give it a readable name;
  with a local planner nothing leaves. The skills that match a request go to that same planner with it. An export writes the part
  without personal values to a file you choose, and nothing sends it. Clear the history to
  delete the file and any damaged copy kept beside it (`world.yaml.bad`), or set `world.enabled: false` in `data/fast.yaml`. See [MEMORY.md](MEMORY.md).
- `app-notes.json` (`runtime/appnotes/`): short notes the user writes or says about an app (at
  most 10 apps, 5 notes each, 200 characters), owner-only, given to the planner when that app is in front.
  They are read locally and are never uploaded on their own.
- Task page reads (`runtime/notebook/`): successful `read` results live in memory only for the
  current task and reset when the task ends. Identical source and body reads are deduplicated,
  failed reads are not stored, and at most six reads are kept: the latest up to 12,000 characters,
  older ones clipped to a 2,000-character head and 50-character tail with an omission marker,
  within a bounded total. Each is fenced as untrusted page content under
  `<page_text>...</page_text>`. Controls-only mode clears the notebook. A
  denial notice clears prior content. Notes go only to a planner that accepts them; a rolling
  conversation sends new or changed notes and resets when page content is withdrawn.
- Task-scoped OCR cache (`runtime/incremental/`, `runtime/session.py`): local OCR keeps the last
  normalized frame and its labels in memory for one task only, never on disk. It reuses them only
  for the exact process, bundle, window, document, frame, image size and recognition settings; a
  localized change reads a padded crop, while an identity change or malformed reading falls back to
  a full read. Sensitive labels, guarded or ineligible snapshots, revoked permission, stale or
  unsupported captures clear the cache; it is also cleared on turns that do not read pixels and
  when the task ends. OCR labels join the local snapshot and leave only as allowed screen text or a
  picture under the rules above.
- MCP task records (`runtime/mcp/tasks.py`): the local MCP server keeps at most 100 task records
  (identifier, request text, status and short result) in memory only and does not write the request
  text or result to disk.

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

Airflow does not include telemetry or analytics. Its own network paths are account connection and
key verification when the user chooses them, the explicit cloud planner (including its keyless
connection warm-up), a model-discovered vendor's model listing, the judge when it asks the
planner's own model or the one chosen to check, the opt-in live conversation, and fetching missing model files during setup or
first start. Subscription planners run the provider's own program, which makes its own network
requests under its terms. While that account is selected, the `claude` program may be started when
you begin to speak, with Airflow's instructions alone; it receives your request only if a planner
turn needs it, and it is stopped after 20 seconds without one.
Opening a browser or app, or running setup scripts, can also use the network. Passing `--offline`
to `tools/checks/dev_launch.py` adds the Hugging Face offline variables, `AIRFLOW_MODELS_OFFLINE=1`
and `AIRFLOW_CLOUD=0` only to the launched child environment: model hub and project pack
downloads are disabled, missing packs are not replaced, and cloud planning stays local.
Existing local packs are still used. It is not process network isolation, a firewall or OS-level
network isolation. The `runtime` command has no `--offline` switch.

## Your rights

Processing is local unless you enable cloud planning; there is no required account or server of
ours that stores your data. You can inspect, export or delete the local files at any time;
usage history can be paused, exported as aggregate CSV or cleared in Settings > Usage and metrics,
plan memory can be cleared from the app, and saved facts can be forgotten or cleared by voice,
typed commands or `python -m runtime.recall` (`clear` removes every scope). Task notes and the OCR
cache are dropped when a task ends. For privacy questions, open an issue or contact the repository
owner.
