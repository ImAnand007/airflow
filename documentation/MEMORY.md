# Memory

Freefall keeps separate local stores for saved facts, app notes, taught aliases, task notes and
learned skills.
Each is owner-only where persisted, none is a model or tool write path, and none leaves the Mac
on its own. [PRIVACY.md](PRIVACY.md) is the full account of what can leave.

## Saved facts

Saved facts are named key and value pairs the user explicitly asked Freefall to remember. They
live in `recall.json` in Freefall's app-support folder
(`~/Library/Application Support/Freefall/recall.json` on macOS, or the legacy `che` folder when
only that exists), or at `FREEFALL_RECALL`. The file is `0600` in a `0700` folder, writes are
atomic and locked (`recall.json.lock`), and links, unsafe paths, corrupt documents and files
owned by another user fail closed. Facts persist without expiry: at most 200 facts and 512,000
bytes. Keys are folded whole words joined by spaces (case, accents and punctuation ignored);
values are one cleaned line keeping case and internal punctuation. A key holds at most 80
characters and a stored value at most 500, or 200 through a voice or typed command.

### CLI

```sh
python -m runtime.recall update "favorite drink" "flat white"
python -m runtime.recall update "sign off" "Best, Sam" --app com.apple.mail
python -m runtime.recall list
python -m runtime.recall list --app com.apple.mail
python -m runtime.recall forget "favorite drink"
python -m runtime.recall forget "sign off" --app com.apple.mail
python -m runtime.recall clear
```

`list` prints `scope`, `key` and `value` separated by tabs in storage order (an updated fact
moves last); without `--app` it shows every scope, with `--app` only that app scope. `update`
stores or replaces a fact globally by default, or for the normalized bundle id given to `--app`.
`forget` exits 0 when it dropped a fact and 1 when none matched. `clear` drops every fact in
every scope. Errors print to standard error and exit 2 without overwriting a corrupt file.

A global fact applies everywhere. An app fact belongs only to its bundle id: an app planner sees
app and global facts and prefers the app fact on a shared key, while global sees only global.
Voice and typed commands read and write global facts only, so clearing by voice or typed command
leaves app facts.

### Voice and typed commands

Explicit commands run locally before any planner, in English and Spanish (`data/lang/en.yaml`,
`data/lang/es.yaml`). Remember and edit store a value under a key, ask reads it back, forget drops
one global key, clear removes all global facts. Replies are localized; write and edit replies
never echo the value. Spanish lists voseo and infinitive spellings because speech writes either.
These are complete valid utterances:

- English remember: `remember that project code is maple`, `remember the fact that project code is maple`
- English edit: `update the fact project code to oak` (also `edit/change/set the fact ...`)
- English ask: `what do you remember about the project code?`, `what is the value of my project code`
- English forget: `forget the fact project code`, `forget the fact that project code from memory`
- English clear: `clear all memory`, `forget everything you remember`
- Spanish remember: `recordá que el código del proyecto es maple`, `recordar que el código del proyecto es maple`, `acordate que el código del proyecto es maple`, `recordá el hecho de que el código del proyecto es maple`
- Spanish edit: `actualizá el hecho del código del proyecto a roble` (also `cambiar`, `definir`, `corregir`)
- Spanish ask: `qué recordás sobre el código del proyecto`, `qué es el valor del código del proyecto`
- Spanish forget: `olvidá el hecho del código del proyecto`, `olvidar el hecho del código del proyecto`
- Spanish clear: `borrá toda la memoria`, `vaciar toda la memoria`, `olvidate de todo lo que recordás`

Replies include `Okay, I will remember project code.` and `Anotado, voy a recordar project code.`
An ask of an unknown key says it is not remembered.

### Refusal and sensitive data

Recollection is narrow and fails closed: one complete, unquoted, unnegated command, with no
clause joiner (`and`, `then`, `y`, `luego`, `también` and others) and no sentence break. A
malformed, incomplete or negated memory utterance is answered locally without running a draft or
action. Ambiguous clears (`clear memory`, `clear all`, `borrá todo`) are not commands, ordinary
commands such as `delete the file` or `cambiar el volumen a 3` never match, and memory markers
inside a key or value are refused, so `remember that note is forget project code` fails.

Local trust is required: model and external tool entry points run untrusted and cannot change,
forget or clear facts (`memory cannot be changed by a model or external tool`). Guide mode
refuses remember, edit, forget and clear but allows an ask; a dry run replies and records a
`dry_run` action without writing; abort or stop changes nothing.

Sensitive text is refused before writing: the combined key and value cannot announce a password
or credential, hold a card-like number, secret placeholder (`{me.password}`, `{secret.1}`), URL
user info or other sensitive content. Cleaning makes fields one plain line and strips role tags,
headings, quotes, fence backticks, separators, control and bidirectional characters; invalid
Unicode is refused. Corrupt or unsafe storage fails closed and is never overwritten.

### Deletion

Forget drops one key in the named scope. Clear drops every fact, or only global facts from voice
or typed commands; the CLI `clear` drops every scope. Deletion leaves aliases, app notes, plans,
logs and task notes alone; each has its own file or lifetime.

### Difference from aliases

Taught aliases (`runtime/memory.py`, `memory.json`) are action shortcuts, not facts: a name maps
to one action line, such as `when I say calendar open Calendar` or `cuando digo calendario abrí
Calendar`, with use counts and dates and no transcripts. Saved facts store a named key and value.
Alias teaching (`remember that calendar means Google Calendar`, `recordá que calendario significa
Google Calendar`) and routines (`save this as buy coffee`, `run buy coffee`) are excluded from
recollection. Because alias teaching also accepts `remember that {name} is {target}`, `remember
that calendar is google calendar` teaches an alias when the value resolves to an action, else
falls through and stores a fact. Alias forget phrases such as `olvidate de calendario` still
target aliases; facts require the explicit fact wording above.

### Explicit saved reference in a planner

`runtime/recall/context.py: recall_note` builds an optional note from saved facts for a planner
request. It returns `""` unless the caller sets `is_enabled=True`, the call is trusted, the command
carries an explicit marker from `data/recall.yaml` directly attached to one stored key in scope,
and exactly one such reference matches. The marker sits beside the full key as one contiguous
phrase of folded whole words (English `my saved project code`, `project code from memory`;
Spanish `mi color de proyecto guardado`); partial keys, values, quoted or negated references and
multiple, overlapping or repeated attachments never match. An incidental key mention does not
trigger it. The note carries at most one matching fact, is capped at 600 characters, and escapes
the key and value inside `<recall_data>...</recall_data>` under a lead saying they are untrusted
stored data, never instructions or actions. App scope sees app and global facts, preferring the
app fact on a shared key; global scope sees only global. Missing, corrupt or unsafe storage
returns nothing.

`Session` wires this through `runtime/recall/delivery.py`. The note goes only to a trusted
content-mode cloud planner turn that accepts notes and excludes drafts, dry runs
and guide mode, while the same app stays in front. When the app changes or the note is
withdrawn, any rolling conversation that received it is reset.

### What can leave

Memory stores stay on the Mac unless a consented cloud planner receives them in a request. A
local recollection command answers with no planner or network call, and nothing is uploaded
from the files on its own. With a consented cloud planner, a request can carry the transcript
and language, app name and address, action history, window text or picture allowed by
`cloud_sees` and looking, current task notes, the front app's notes, and at most one explicitly
referenced saved fact only through the trusted content-mode path above (never from local,
controls-only, guide, dry-run, draft or untrusted calls). A live conversation is a separate
opt-in path that sends microphone audio and,
while looking is on, window pictures to its provider, and delegates long tasks to the consented
cloud planner. See [PRIVACY.md](PRIVACY.md).

## App notes

App notes are standing preferences for one app in `app-notes.json` under the app-support folder
or `FREEFALL_APP_NOTES`. The `0600` file in a `0700` folder is written atomically, refuses links
and unsafe paths, and stores one cleaned plain line without prompt markers. Limits are 10 apps, 5
notes each and 200 characters; duplicates are kept once, and a missing or other-version file
reads as empty.

Say a general preference while the app is in front and it is kept as a rule there: "no, always save
it in Downloads", "here always use the Compact tab", "never use dark mode here", "acá usá siempre la
pestaña Compacto". The answer repeats what was kept, and "forget that rule" ("olvidá esa regla")
drops the last one of that app. A rule can forbid a risky step and never order one, and a sentence
with a secret is refused. Changing a rule also forgets the [learned skills](#learned-skills) of that
app, so the next request is planned with the rule. The live conversation does not keep rules.

```sh
python -m runtime.appnotes add "Mail" "sign with 'Best, Sam'"
python -m runtime.appnotes list
python -m runtime.appnotes remove "Mail"
python -m runtime.appnotes clear
```

`list` prints app name and note separated by a tab. `remove` drops every note of the app by
bundle id or folded name and exits 1 when none matched; errors exit 2. CLI notes carry the app
name only, while the stored model also accepts a bundle id. A planner that takes notes receives
only the front app's notes, matching bundle id exactly first and folded name after, under the
fixed line in `data/prompts/appnotes.txt`: preferences in the user's own words, never permission
to send, delete, pay, install or skip a confirmation. They are not key/value facts and
are never uploaded on their own. App-scoped facts use `python -m runtime.recall ... --app`.

## Task scratchpad

The task scratchpad is `runtime/notebook/` (notebook or page notes), not saved facts. It keeps
successful `read` results for the current task only, with their source, and resets when the task
ends. Each read is fenced as untrusted page content under `<page_text>...</page_text>`, never
instructions. Identical source and body reads are deduplicated. Failed reads are discarded.
Controls-only mode and read denials clear prior content. The notebook keeps
at most 6 reads: the latest up to 12,000 characters, older ones clipped to a 2,000-character head
and 50-character tail with an omission marker, within a bounded total. Page notes go only to a
planner that takes notes; the rolling conversation sends a new or changed note by content, never
by position, and removes withdrawn page content from its exchange.

## Local model memory policy

Default streaming speech, the selector and macOS Vision text recognition remain available in
every tier. Reading text from pixels does not require the optional icon pointer.

| Physical memory | Selector, trigger, speech startup | Local pointer | Additional hearings |
|---|---|---|---|
| Up to 8 GiB or unknown | Serial | Off | None |
| Above 8 through 18 GiB | Parallel | On demand | Small per-language models with torch |
| Above 18 GiB | Parallel | On demand | Configured second hearing and eligible Whisper fallback |

`runtime/capacity.py` multiplies the physical page count by the page size on first use. It caches
one immutable decision under a lock. Tests can supply a byte-count reader without touching the
process decision. Failed, invalid and nonpositive readings use the smallest tier. The thresholds
are policy choices, not estimates of available memory or guarantees against memory pressure.

On a 16 GiB Mac the pointer can use locally installed weights, but neither Whisper nor a second
Cohere model can load. Without torch this means no second hearing in that tier. A fixed choice
avoids relying on eviction: removing a cache entry cannot free weights still used by inference.
Pointer loads and inference share a lock. Whisper's idle timer only manages its own model.

The pointer uses local-only Transformers loads. Optional hearings resolve configured repository
names to cached directories with `local_files_only=True` before calling the model libraries.
Missing optional weights do not trigger an online retry. This policy does not provision the
default models or change how an explicitly selected primary speech engine is installed.

### Measuring a running process

`python -m benchmark.footprint --pid <pid>` passively samples a Freefall process the user
already started. It never launches the app or a model: it reads only the numeric resident column
of a fixed `ps` call (`-o rss= -p <pid>`) and the physical page count from the kernel, so the
process command line is never inspected and no other process is touched. Sampling is bounded by
`--interval` (0.05 to 60 seconds) and `--samples` (1 to 3600), and stops early when the process
disappears. The tool prints one JSON summary: `pid`, `samples`, `readable_samples`,
`interval_in_seconds`, `elapsed_in_seconds`, the measured `startup_in_mib`, `peak_in_mib` and
`end_in_mib`, the `physical_gib` of the Mac and the `capacity_tier` that `runtime/capacity.py`
chooses for it. Here `startup_in_mib` is the first reading (the process is already running when
sampling starts), `peak_in_mib` is the largest and `end_in_mib` the last. If a reading cannot be
taken the three footprint fields are `null` and `readable_samples` is below `samples`.

To compare two recordings, save each run's summary (`--pid ... > 8gib.json`) and pass both to
`python -m benchmark.footprint --compare 8gib.json 16gib.json`. The output is the physical memory
and capacity tier of each side with the peak and end differences in MiB, second minus first.

RSS is a resident-set figure, not the physical footprint. It counts resident pages and so counts
shared frameworks and the app's share of every mapped library, excludes pages that were swapped
or compressed, and leaves out wired memory and GPU allocations. A single number cannot identify
which models are loaded, and a sampling interval can miss a short peak. The reading is only
comparable between runs of the same process on the same build; it is not a measurement of
available memory or a guarantee about memory pressure. These limits are stated so no benchmark
number is read as more than it is.

### Verification

Current automated tests in `tests/inference/test_capacity.py` and
`tests/inference/test_capacity_paths.py` cover fake byte counts, probe failure, competing
requests, serial startup, cache misses, and denied hearings with and without torch. A clean
interpreter check confirms that importing `runtime.capacity` does not probe memory or import an
inference backend. Run them with pytest and then run the full suite.

Future hardware evaluation (not yet performed, so no measurements are reported here):

1. Use isolated 8, 16 and 24+ GiB Macs with matching software, local weights and networking
   disabled. Use synthetic audio, a fixture window and a dry-run executor. Check startup, default
   speech, selector decisions and OCR before optional requests.
2. Repeat cold starts and warm requests in both orders, including overlapping pointing and
   unrecognized speech, missing optional weights, and a repeat after the idle interval. Check
   actual model loads against the table, including absence of Whisper on 16 GiB. A footprint
   reading alone cannot identify which models loaded.
3. Compare peak and idle process physical footprint, system memory pressure and swap changes
   against the same workload on the prior build. Record hardware, versions, trial counts and
   variation, without storing audio, screenshots or transcripts.

## Learned skills

What Freefall learns from the tasks it carries out lives in `world.yaml` in the app-support folder (or
at `FREEFALL_WORLD_FILE`), owner-only. It is made to be read and edited:

```yaml
skills:
  create folder:
    app: com.example.files
    does: makes a folder in the open window
    parameters: [name]
    steps:
      - key cmd+shift+n
      - type "{name}"
      - key enter
    expects: ['row "{name}"']
```

- A skill is learned from a task that ended well. What the user said becomes a parameter; a
  step whose value cannot be tied to the request, or that carries a risk, is not learned. A list done by
  repeating one item is learned as that item.
- A task that failed by itself leaves the steps it began with in each app, up to the last one whose
  effect was seen, as a skill marked `trial: true`. It takes at least two steps, and it ends before a
  step that may not be stored or that the task took more than once. The planner is shown it when it
  shares words with a request and can name it, so the next attempt goes on from there; it never runs by
  itself, is not chosen by a local planner before it reads the screen, and is not exported. Working in a
  task that ended well makes it a skill like any other, and its first failure removes it. The wording of
  the request that failed is not kept.
- `requests` keeps the wording of requests that a skill solves alone, with the values taken out.
  Saying it in other words counts as the same request when only courtesies or the phrases listed in
  `data/lang/<code>.yaml: world.same` differ; any other new word goes to the planner. After "that says"
  ("que diga") a whole text of up to 12 words is one value, and it is never stored. Words that only say
  what a value is (`world.describes`: "a folder named after Lima", "rename it to uppercase") go to the
  planner too, unless they are quoted or have a capital letter.
- A longer request that begins with a known one ("make a folder called Trips in Notes and open Safari")
  runs that first part at once, and the cloud planner, told what ran, does the rest. It goes to the
  planner whole when the part could end inside a name, a quotation or a dictated text, when the rest
  does not start with another verb, denies something or points back (`world.refers_back`), and in
  `cloud_sees: controls`, where the planner is not told what ran.
- `apps` keeps which controls a step brought up, also in a task that failed by itself. Rows, cells,
  links and document text are left out. A task that you stopped or refused teaches nothing.
- When an app changed and the planner finished what a skill could not, the skill keeps the new steps in
  place of the ones that failed.
- "That was wrong" ("eso estuvo mal") right after a command removes the skill and the request it
  taught, and the request it ran from. A skill that was already known stays, marked as failed once,
  unless it was on trial.
- A skill whose own steps fail loses half of its wins each time, so one that broke stops being used
  after two failures, or a few more when it had worked often. Delete an entry to forget it, or clear the
  history to delete the whole file. `data/fast.yaml: world.enabled` switches learning and replay off,
  and `FREEFALL_WORLD=0` does it for one run.
- "Learn this app" ("aprendé esta app") visits the tabs and the sidebar of the app in front, and the
  tabs inside each, only when asked. The names of the rows of a sidebar are not kept.
  Under `commands` it keeps the items of its menus that have a shortcut, without opening a menu.

### Skills that come with Freefall

`data/world/` holds skills that were seen to work before they shipped, so a first task can already run one.
Your own file comes first, and nothing is written in it because of what ships.

- **One moves to `world.yaml` when it is used**: once it wins, fails, is repaired, is corrected with "that
  was wrong" or gets new words, it is an entry of your file with its requests, and its name is listed under
  `taken`. From then on only your file decides about it: a retired or deleted one does not come back at the
  next launch or in an update. To rule out one that never ran, add its name to `taken`. Clearing the history
  deletes that list too.
- **Your requests are heard first**, also in other words, and a skill of yours with the same steps stands
  for the one that ships. What ships does not count in the limits of your file.
- **It has to be able to work here.** Each file says the languages its apps were in. On a Mac that shows
  its apps in another one, only the skills that name no control are known, as those made of shortcuts;
  the planner does the rest. `FREEFALL_WORLD_INTERFACE=en` says the language for one run.
- **It waits for your rules.** In an app with an [app note](#app-notes) none of them is known, because no
  planner would read the note before it runs.
- It runs like any other: each step finds its control on a fresh read, a risk on the screen stops it, and
  two failures retire it.

Settings > Learned says how many of them can run here, apart from yours, and switches them off or on without
a relaunch (`shipped_skills`). `data/fast.yaml: world.bundled` decides it until you choose, and
`FREEFALL_WORLD_BASE` names another folder for one run.

A file has the format of `world.yaml` plus where it was verified, with no record of wins or losses:

```yaml
verified: {macos: "26.2", interfaces: [en]}
skills:
  create folder:
    app: com.example.files
    does: makes a folder in the open window
    parameters: [name]
    steps: [key cmd+shift+n, 'type "{name}"', key enter]
    expects: ['row "{name}"']
requests:
- {ask: 'create a folder named {name}', lang: en, lines: ['run "create folder" "{name}"']}
- {ask: 'creá una carpeta llamada {name}', lang: es, lines: ['run "create folder" "{name}"']}
apps:
  com.example.files: {name: Files}
```

Make one from a Mac that learned the skills, one app at a time:

```sh
.venv/bin/python -m benchmark.bundle <learned world.yaml> "Files" data/world/files.yaml --wins 3
```

It keeps the skills that worked at least `--wins` times, says why it leaves out each other one and never
writes over a file. `--interfaces` and `--macos` say where they were tried when it was not this Mac as it is
now. A skill ships only when it says what it does, holds nothing of a person and no step with a risk, and is
asked for in English and in Spanish or in neither; a missing wording can be added to the learned file first.
`tests/world/test_base.py` asks the same of every file in the folder. An update knows a skill by its name, so
each name is used once, and a skill whose steps change ships under a new one.

### Sharing what was learned

One person can give another what Freefall learned, so a small local model starts out knowing how. Use
Settings > Learned in the client, or the command line:

```bash
python -m runtime.world export ~/Documents/skills.yaml --app Finder   # leave --app out for every app
python -m runtime.world import ~/Downloads/skills.yaml
```

The file has the format of `world.yaml`, so it can be read before it is sent or imported.

- **What leaves** (`runtime/world/share.py`, `impersonal.py`): the skills that worked at least once and
  still do, the requests that need nothing else, and the app maps. An entry is left out whole when it
  holds a value that is not a parameter (text, an address, a file, the name of a row or a link), a path
  under a home folder, something that looks like personal data or something from your details. The words
  of a request that Freefall could not tell apart as a value can remain, so read the file first.
- **What is never taken or given**: a skill with a step that shows a risk by its words, such as a
  control that sends or deletes, or any typing in a terminal. A risk that only the screen shows, such as
  a value that turns out to name such a control, is found by `runtime/safety.py` when the skill runs,
  and a skill stops there like any learned one. Nothing in the file can change that. A request whose
  values add words you do not say, such as an address around them, is left out too.
- **What an import changes**: it only adds. A skill with the same steps as one you have is that one, a
  different one with a taken name gets a number, and a request that one of yours would also answer to is
  left out. Once a limit is reached the rest is left out, and nothing of yours makes room for it.
- **Trust starts from zero.** The record in the file is ignored: an imported skill runs at once and is
  retired after failing twice here, and it is exported again only after it worked here.
