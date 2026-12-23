# Benchmarks
Airflow's task benchmark runs one request and checks the state it leaves on the Mac or in a local
page. `benchmark/tasks.py` holds the runner, the checks and the loader. The checked-in task sets
are:

- `data/eval/agent_tasks.yaml`: public web and macOS tasks.
- `data/eval/web_tasks.yaml`: public browser tasks grouped by kind.
- `data/eval/interface_tasks.yaml`: two tasks for each interface control kind.
- `data/eval/sight_tasks.yaml`: canvas-only pages served from `benchmark/sight/`.
- `data/eval/background_tasks.yaml`: tasks that run while another app stays in front.

This page covers the task benchmark, the generated set, its local fixtures, and how to compare
runs without leaking a holdout. Synthetic offline vision and picture checks are in
[VISION.md](VISION.md).

## The generated set
`benchmark/generate.py` writes a task file in the same YAML format as `agent_tasks.yaml`, so the
normal loader validates and runs it. Input is `data/eval/generator.yaml`: six goals, their local
pages, five paraphrases per goal per language, and seed values. The generator is deterministic:
same seed, input file and code give a byte-identical file; it reads and writes only YAML, with no
app, page, model or network call.

Each generated task has:

- a unique id with the seed, goal and paraphrase number;
- one Spanish and one English request; across a goal's five tasks each language uses each of its
  five paraphrases once. Spanish patterns include voseo (`abrí`, `desplegá`, `pasá`) and the
  infinitive the speech model often writes (`abrir`, `seleccionar`);
- a start line opening one page under `http://127.0.0.1:4174/local/` with a page seed derived from
  the run seed;
- explicit outcome checks: at least one for the address hash and one for visible text, an answer
  or the action line the agent carried out;
- tags `generated`, `interface` and the goal id in the checked-in set, plus `seed-<seed>`.

The seed appears in the first comment, the report line and every task id and tag.

## Generate and list
Serve local pages from the sight root, write generated files outside the repository, validate
them with the loader:

```
.venv/bin/python -m http.server 4174 --bind 127.0.0.1 --directory benchmark/sight
.venv/bin/python -m benchmark.generate --seed 20261218 --out /tmp/generated_tasks.yaml
.venv/bin/python -m benchmark.tasks --file /tmp/generated_tasks.yaml --list
```

Run the generated file like any task set:

```
.venv/bin/python -m benchmark.tasks --file /tmp/generated_tasks.yaml --lang es --lang en --verbose
```

Without `--seed` the generator picks and reports a random non-negative seed. `--goals menu,counter`
limits goals, `--data` points to another generator file such as a private holdout, and `--out -`
writes standard output. Generated files are run artifacts, not committed; keep holdouts outside.

## Goals and local fixtures
Fixtures live in `benchmark/sight/local/`, separate from canvas-only pages at the top of
`benchmark/sight/`. They use real labelled HTML controls, so tasks exercise accessibility, not
pixels only. Menu, tabs, selection, form and slider pages use `?seed=N` to vary order, selected
state or start; the counter starts at zero. Each page writes its outcome to its hash and title.

| Goal | Fixture | Requested outcome | Outcome checks |
|---|---|---|---|
| `menu` | `menu.html` | a menu item chosen | hash `#menu=<menu>&chose=<item>`, status `Chosen: <item>`, a press or open action |
| `tabs` | `tabs.html` | a tab selected and its code read | hash `#tab=<tab>`, panel code in page text and answer |
| `selection` | `selection.html` | a row selected and its number read | hash `#row=<label>`, status `Selected: <label>`, number in answer, a press or open action |
| `slider` | `slider.html` | a value set | hash `#value=<n>` within three of the target, a drag or key action |
| `form` | `form.html` | name and email typed | hash `#name=<name>&email=<email>`, both values in page text, a type action |
| `counter` | `counter.html` | the processing button pressed several times | hash `#count=<n>`, status `Processed: <n>`, number in answer, a press or open action, a step limit of 6 per press (minimum 12) |

HTML pages use English status labels for both spoken languages. Custom catalogs must include the
bilingual `status_labels` mappings shown in `data/eval/generator.yaml` for `menu`, `selection`,
`form` and `counter`, plus every outcome field for checks and templates, including the tab `fact`.

An already selected tab needs no press, but its hash, code and answer must agree. Row and counter
answers must contain the requested number as a whole token. Form and counter hashes must match
through the end of the URL, so extra characters fail.

The counter button disables itself for 1200 milliseconds per press, then increments and re-enables;
presses while disabled are ignored, so the agent waits and looks again. The time limit allows for
every delayed press. The slider fixture accepts `?start=<n>&want=<n>` and starts at least 37 points
from the target, so a task cannot pass without moving the control.

## Reproducible comparison
To compare two models or agents on the same generated set:

1. Choose and record one seed, or a short fixed list.
2. Generate the same YAML from the same generator input and fixtures.
3. Run `benchmark.tasks` with the same `--file`, languages and browser on both agents.
4. Compare saved JSON reports and the per-tag table, not just the total.

Changing the seed changes paraphrase-to-value pairing, not the goal set; running the same seed twice
checks reproducibility. Compare generated files with `cmp` or SHA-256 before a run.

## Keeping a holdout separate
The checked-in `generator.yaml` is the development set. A holdout needs its own data:

- Keep holdout generator, seed list, YAML and reports outside the repository; pass the file with
  `--data` and write output outside the tree.
- Do not tune fixtures, paraphrases or checks against holdout results; fix the cause and keep the
  original holdout seed on record.
- Do not commit a holdout seed, report or screenshot; the file header seed reproduces it privately.
- If a holdout seed or file is published, retire it and draw a new one.

The public generator keeps five paraphrases per goal per language; holdouts add their own in the
same schema without code changes.

## Validation
`tests/benchmarks/test_generate.py` loads generator input, checks five paraphrases per goal and language,
generates and parses a file with `benchmark/tasks.py`, and checks unique ids, seed tags, fixture
reporting, slider margin and counter delay, with no page, app or network use.

## Offline routing latency
Measure the local router without a desktop, page, microphone, model or network call. Both commands
run the fixture tasks through the local rules, print a JSON summary and leave no state behind:
they do not move the cursor, type, open apps or change saved choices.

```sh
.venv/bin/python -m benchmark.long_routing --repeats 3
.venv/bin/python -m benchmark.routing_latency --repeats 3
```

`long_routing` runs final parsing and task detection over 814 fixture plan challenges per repeat
(2,442 timed invocations over three repeats). Its digest is a SHA-256 over each task's canonical
steps and task flag; repeats that differ fail with an error, so an equal digest confirms identical
routing output. Its distribution includes the first call.

`routing_latency` runs 1,658 short quick tasks per repeat and reports complete and incremental
partial latency. The first call is reported separately and left out of its percentiles.

Measured on Apple silicon after grammar indexing:

| Routing benchmark | p50 | p95 | p99 | Mean |
|---|---:|---:|---:|---:|
| `long_routing --repeats 3` | 2.8 ms | 3.6 ms | 3.8 ms | 2.5 ms |
| `routing_latency --repeats 3`, complete | 0.3 ms | 1.0 ms | 1.1 ms | |
| `routing_latency --repeats 3`, partial | 0.1 ms | 0.3 ms | 1.0 ms | |

These measure routing alone. Do not combine them with end-to-end measurements.

## Everyday commands with no model

`benchmark/instant` says each command of `data/eval/instant` word by word to the real command loop, over made-up
screens, with fakes for the hands, the local selector and the planner. It tells which ones the rules carry out alone,
whether the lines are right, whether one ran before the sentence ended and whether a rule acted on a text that was
not for it.

```sh
.venv/bin/python -m benchmark.instant --failures
```

`development` and `second` are the lists the rules are worked on with; `heldout` was written apart and no rule is
tuned on it. Measured on 22 Dec 2026, commands carried out right with no model, before and after the everyday
commands were added:

| Part | Commands | Before | After | False triggers before | After |
|---|---:|---:|---:|---:|---:|
| `development es` | 158 | 40% | 97% | 0 of 34 | 0 of 34 |
| `development en` | 158 | 36% | 98% | 0 of 34 | 0 of 34 |
| `second es` | 120 | 29% | 81% | 1 of 60 | 1 of 60 |
| `second en` | 120 | 21% | 84% | 3 of 60 | 1 of 60 |
| `heldout es` | 62 | 35% | 81% | 3 of 25 | 3 of 25 |
| `heldout en` | 62 | 34% | 84% | 0 of 25 | 0 of 25 |

`roads` holds everyday requests that took the wrong road until 23 Dec 2026: something to play in front of the person, and
an order after a search, with searches that only look like one. It was written together with the rules it checks:

| Part | Commands | Before | After | False triggers before | After |
|---|---:|---:|---:|---:|---:|
| `roads es` | 16 | 69% | 100% | 14 of 20 | 0 of 20 |
| `roads en` | 16 | 69% | 100% | 13 of 20 | 0 of 20 |

In the other parts only one line changed with those rules: the false triggers of `heldout es` went from 3 to 2. Of 27
more orders after a search, written before the last verbs were added, 18 were kept out of the search, against 4 before.
Of 46 pairs of nouns and titles, one ("wait and see it all") was cut. Those 46 hold no search for something that does two
things ("apps to record and share my screen"). A review of 33 more searches found 16 of that kind cut: since `purposes` of
`search_orders` all 16 stay whole. The list was written after reading them, and one that it does not name ("trabajos para
estudiar y hacer un posgrado") is still cut.

The failures of `heldout` were read once these numbers were taken. One fix came after that reading (a song or a video
told and not named is never searched for): it took the false triggers of `heldout en` from 1 to 0.

The rules decide in 0.2 ms at the median and 1.1 ms at the 90th percentile. These are fakes: no key was pressed on a
Mac.

## Local selector smoke
An optional local check of the selector and prefilter. It requires already available complete
selector and prefilter folders under `--models`, forces offline model access, does not download,
and uses fake snapshots and no executor:

```sh
.venv/bin/python -m benchmark.selector_smoke --models models --repeats 4
```

It reports the initial result after load, `warm_up`, and aggregate per language requests and
timings for 48,160 button screens with the same twelve synthetic actions repeated (six per
language). It is limited to smoke testing and in-memory simulated inputs.

## Offline speed benchmark
`benchmark/speed/` measures how long Airflow itself takes, from the end of speech to the first
action and to done, with the parts that are slow and outside its code simulated. It runs the real
session loop, action parser and safety rules, and replaces only the brain, the app and the
executor with stand-ins (`benchmark/speed/fakes.py`); no Mac is driven, no model or network is
used, and nothing is written outside `benchmark/out/`.

```sh
.venv/bin/python -m benchmark.speed --runs 30 --seed 1 --first-line-ms 600 --line-gap-ms 40 --app-delay-ms 20
```

`--runs` (30), `--seed` (1), `--first-line-ms` (600), `--line-gap-ms` (40) and `--app-delay-ms`
(20) are the defaults; `--out` writes JSON to `benchmark/out/speed.json`. It prints two tables: the
raw clocks and the overhead with the simulated model and app time removed. One run on this machine
(Apple silicon, the defaults above, five scenarios):

| Scenario | first p50 | first p95 | done p50 | done p95 | calls | acts |
|---|---:|---:|---:|---:|---:|---:|
| one-line | 617.1 | 688.6 | 672.9 | 753.2 | 1 | 1 |
| three-lines-one-reply | 616.8 | 680.6 | 1177.1 | 1253.6 | 1 | 3 |
| two-rounds | 610.6 | 681.4 | 1650.6 | 1789.4 | 2 | 2 |
| eight-strokes | 611.2 | 683.2 | 1090.6 | 1180.2 | 1 | 8 |
| ends-with-done | 581.8 | 671.9 | 639.5 | 731.8 | 1 | 1 |

The first-action overhead is a fraction of a millisecond in every scenario; what shows in the done
column is the loop's own waiting between turns (about 350 to 390 ms for the two multi-turn
scenarios). `tests/benchmarks/test_speed_loop.py` keeps every scenario under `OVERHEAD_BOUND_MS`
(6000) and checks that one seed repeats.

## Offline learning benchmark
`benchmark/learning/` compares each task without learning and with it (`runtime/world/`). It runs the
real session loop, learning, store, action parser and safety rules on small fake desktops
(`benchmark/learning/desk.py`) with a scripted planner that knows how each task is done. No Mac is
driven, no model or network is used, and what it learns goes to a temporary file.

```sh
make bench-learn
.venv/bin/python -m benchmark.learning --turn-ms 1000
```

Every task runs the first time, repeated, with other words, with another value, after a control was
renamed or moved, and once more after that change. Each row reports whether the task was done,
planner turns, steps, and time; `naming` counts the background turns that name a new skill, which
hold nobody and are not in the time.

**The time is computed, not measured.** Every planner turn takes `--turn-ms` (1000), a read 30 ms and
an app 150 ms to show a press, on a clock that only simulated waits move. The numbers are the same on
every run and say nothing about a real model.

The exit code is 1 when learning made a task worse: not done, more planner turns, or slower. The
first run after a change may be slower by one wait for a control that is gone, because the skill looks
for it before the planner takes over: 1 s for its first control on a screen that is ready, 3 s for a later one. That loss shows as a negative `saved`.
`tests/benchmarks/test_learning.py` runs it in under a second.

## Offline context and recognition measurements
`benchmark/speed/context.py` and `benchmark/speed/recognition.py` report deterministic synthetic
work counts, not timings. They are checked by fake tests that replace real OCR, apps and executors
with in-memory stand-ins:

```sh
.venv/bin/python -m pytest -q tests/benchmarks/test_context.py tests/benchmarks/test_recognition.py
```

Run these targeted tests instead of live benchmarks (`benchmark.tasks`, `benchmark.vision_chain`,
`runtime --doctor`, local selector smoke or any timed run). The fake tests construct synthetic
snapshots and Pillow frames with no screen capture, microphone, model, network, real app or paid
call.

### Context rendering
`context.py` builds five fixed synthetic snapshots: 300 "Like" buttons, 45 menu items and 30 text
lines, with one target (`sparse`, `focused`, `selected`, `menu`, `late`). It compares compressed
`task_screen_text` (private false, values true, transcript query) with uncompressed `screen_text`
(private false, values true). Each cell is lines, characters, window elements and whether the
target line is present:

| Variant | Compressed | Uncompressed |
|---|---|---|
| `sparse` | 45 lines, 1784 chars, 3 elements, target yes | 262 lines, 6259 chars, 220 elements, target yes |
| `focused` | 45 lines, 1791 chars, 3 elements, target yes | 262 lines, 6247 chars, 220 elements, target no |
| `selected` | 45 lines, 1779 chars, 3 elements, target yes | 262 lines, 6247 chars, 220 elements, target no |
| `menu` | 44 lines, 1763 chars, 2 elements, target yes | 262 lines, 6247 chars, 220 elements, target no |
| `late` | 45 lines, 1783 chars, 3 elements, target yes | 262 lines, 6247 chars, 220 elements, target no |

The tests require every compressed screen to keep its target line, use fewer than half the lines
and characters of the uncompressed screen, and repeat identically on a second run. Failover is not
involved here; the target is included by the compressed rendering in every variant even when the
uncompressed screen omits it.

### Incremental recognition
`recognition.py` draws 320x200 (`1x`) or 640x400 (`2x`) marker windows with Pillow and reads them
with a deterministic `MarkerReader`, not real OCR. Settings are `en-US`, minimum confidence 0.4,
one word per line, UI level. Counts are `OCR calls/full reads/crop reads/crop attempts/input
pixels`:

| Variant | Scale | Full | Incremental |
|---|---|---|---|
| `identical` | 1x | 3/3/0/0/192000 | 1/1/0/0/64000 |
| `identical` | 2x | 3/3/0/0/768000 | 1/1/0/0/256000 |
| `localized` | 1x | 2/2/0/0/128000 | 2/1/1/1/72960 |
| `localized` | 2x | 2/2/0/0/512000 | 2/1/1/1/270080 |
| `remote` | 1x | 2/2/0/0/128000 | 2/2/0/0/128000 |
| `remote` | 2x | 2/2/0/0/512000 | 2/2/0/0/512000 |
| `scroll` | 1x | 2/2/0/0/128000 | 2/1/1/1/86400 |
| `scroll` | 2x | 2/2/0/0/512000 | 2/1/1/1/324992 |
| `seam` | 1x | 2/2/0/0/128000 | 2/2/0/0/128000 |
| `seam` | 2x | 2/2/0/0/512000 | 2/2/0/0/512000 |

Assumptions and failover: identical frames reuse the cached read; localized and scrolled changes
read a padded crop; remote changes and labels crossing the crop seam fall back to full reads with
the same work as full reads; an unknown variant raises `ValueError`. Tests check label parity
between incremental and full reads, identical normalized labels across scales, and identical
counts on repeat runs. These counts measure synthetic marker geometry only and promise nothing
about real-window OCR latency, label accuracy or end-to-end performance.

## Vision chain
On macOS, from the repository root:

```sh
.venv/bin/python -m benchmark.vision_chain --runs 20 --json
.venv/bin/python -m benchmark.vision_chain --runs 20 --scale-1x --json
```

`--runs N` (default 20, at least 1) sets measured runs per mode and scene; `--json` is the default
output, and `--scale-1x` scales only the 1x synthetic grab before OCR through production
`scale_for_text`; JSON reports `scale_1x`, mode counts and percentiles pooled across both scenes,
and per-scene results. Without `--scale-1x`, both synthetic windows are read natively by production
`vision.augment` with local macOS Vision OCR, in forced `accurate`, forced `fast` and default `ui`
modes (fast, then accurate only when fast finds no usable label). `vision.augment` requests whole
lines (`max_words_per_line=1`), so each OCR line is one label, not per-word labels. `scale_for_text`
upscales a 1x image to 2x with Lanczos when its pixels match the integer point frame and fit
source limits, else keeps it. Normal local capture scales via `scale_window` and rechecks the
window; the memory grab skips capture, so `--scale-1x` adds that scaling to timed `vision.augment`.
One untimed warm-up per mode and scene precedes the measured runs, so these are warm figures with
no cold-start result. Timings cover only `vision.augment` with an in-memory grab and local OCR,
including its privacy checks and element building, and exclude screen capture, permissions,
picture preparation, pointer models, planning and actions; synthetic privacy probes run outside
the timings, and mode percentiles pool both scenes. Interpret label counts against synthetic
truth: expected labels absent from the accessibility tree are matched only when their center
lands in the truth box after case and accent folding; matching text elsewhere is `wrong_position`,
absent text is `missing` and extras are `unmatched`; the accessibility-known label must not be
duplicated. Per-scene JSON also reports three aggregate OCR diagnostics over the measured runs:
`readings_without_labels`, `readings_with_labels_without_added_elements` and
`readings_with_added_elements`. Each measured run falls into one count: the reader returned no
labels (or was not called), returned labels but `vision.augment` added no elements (for example
because labels were already in the accessibility tree, filtered out, or suppressed), or returned
labels and added elements. These are run counts, not label scores: `matched`, `missing`, `unmatched`
and `wrong_position` count labels across frames, so missing expected labels does not mean the reader
returned nothing. The counters are not privacy results; only the separate synthetic
`privacy_checked` and `privacy_suppressed` probes cover privacy paths. In every mode
`privacy_checked` and `privacy_suppressed` should both be 3: denied
looking, a password window title and a synthetic sensitive OCR label each
add no elements (only the sensitive-reading case grabs and reads once before suppression). These
are synthetic controls, not live permissions. Compare only on the same Mac, OS,
libraries, flags and run count; results do not cover real windows, occlusion, animation, changing
content, capture cost, planning, action success or end-to-end latency.

## Frame encoding check
`tools/checks/frames.py` prints the offline cost of the picture pipeline on synthetic windows
(`runtime/frames/measure.py`): the grayscale thumbnail, the change gate and the JPEG encode, with
median and p95 milliseconds for a 1512x982 and a 3024x1964 window. It reads no screen, calls no
model and uses the shipped `frames` policy.

```sh
python3 tools/checks/frames.py
```

Before a live capture, `python -m runtime --doctor` checks the setup and exits: Accessibility,
screen capture through the `runtime/captureprobe.py` self-test (which samples a dense grid so a
flat window is not read as a blank capture), the language packs, the provider key variables and
the microphone. It prints `ok` or the missing item and returns a nonzero status when something is
missing.

## Timing metrics and log coverage

Planner call timing fields measure different points and are not output throughput:

- `ms_first_token`: request start to the first non-empty visible content delta. Reasoning deltas
  are ignored; the field is null when no content delta arrived.
- `ms_first_line`: request start to the first complete syntactically accepted action line,
  including non-effect lines such as `done` or `wait`. It does not mean permission was granted,
  that the line is valid for the task, or that it was executed.
- `ms_total`: request or program start to stream end. It includes consumer delay and time yielded
  to the executor while the stream stays open, so it is not pure provider or network latency.

`ms_to_first_action` on session reports and `ms_first_action` on live and task reports record the
start of the first successful action that is neither an overlay nor a confirmation request,
relative to the end of speech when available. A negative `ms_first_action` means it started before
the speaker finished. These are latency figures, not task scoring: task success is checked
separately from the final screen or page state, so a fast first action can still fail.

Session reports also carry `judge_calls` and `judge_ms`, what the judge spent answering its
questions (`runtime/judging/`). See [Checking results with a fast model](JUDGE.md).

`benchmark.provider_latency` reads only the usage JSONL file passed on its command line and groups
rows by provider, model, routing and modality (`text` or `picture`). It reports p50 and p95 for
`ms_first_token`, `ms_first_line` and `ms_total`, with missing and invalid counts; missing values
are never treated as zero. It does not read the metrics database and does not measure task success
or action validity.

Direct HTTP planner calls append metadata-only rows to `logs/usage.jsonl` (`AIRFLOW_LOGS` changes
the directory). In the normal runtime path, `Dispatch` copies each planner, disables its direct
usage-log write and records metadata events in the local metrics database (`usage.sqlite3`) when
recording is enabled. The database events use `first_ms` for first-token or first-action time,
`first_line_ms` for the first parsed action line and `duration_ms` for call or command duration. The usage log and
metrics database contain no prompts, replies or image data; collecting these timings does not
require recording user content.

## Comparing OpenRouter strategies
The task runner accepts `--routing <strategy>` only with the automatic planner (`--brain auto`, the
default). Each experiment uses the selected OpenRouter account and its saved monthly limit, leaving
saved choices and learning samples unchanged. Live runs operate the desktop and incur provider
charges; they need a dedicated test session with the enabled OpenRouter account and the default
DeepSeek V4.1 Flash model. Offline tests use fake transports and synthetic snapshots.

| Strategy | First text turn | Recovery |
| --- | --- | --- |
| flash | DeepSeek V4.1 Flash | Off |
| reasoning | DeepSeek V4.1 Flash with low reasoning effort on complex requests | Off |
| pro | DeepSeek V4.1 Flash | DeepSeek V4 Pro |
| terra | DeepSeek V4.1 Flash | GPT-6.1 Terra |
| sonnet | DeepSeek V4.1 Flash | Claude Sonnet 5 |
| gemini | DeepSeek V4.1 Flash | Gemini 3.5 Flash |
| routed | Terra on complex requests, DeepSeek V4.1 Flash otherwise | Claude Sonnet 5 |

`reasoning` requests low reasoning effort on complex requests; `routed` does the same on complex
and recovery turns. Picture permissions are independent. Use the same interface battery, languages,
app versions and initial state for each strategy; rotate strategy order, repeat three times and
keep setup failures separate. Per language the runner writes
`routing-<strategy>-<timestamp>.<language>.json`. A complete experiment has 28 tasks, two languages,
seven strategies and three repetitions (1,176 attempts). A test of the routing decision alone
cannot establish completion or cost.

Compare saved reports offline, passing the task runner's strategy as each group name. For example,
with three reports per language for each strategy, run this from the repository root in a separate
folder per experiment:

```sh
.venv/bin/python -m benchmark.routing --baseline flash \
  --configuration flash benchmark/out/routing-flash-*.json \
  --configuration routed benchmark/out/routing-routed-*.json
```

The comparison requires matching task IDs and tags, at least two runs per language and equal repeat
counts. It reports first-action and completion latency, steps, ineffective actions, confirmations,
false activations, cloud calls and cost per success including failed attempts. A win means more
successes per task and language across repeats. Setup failures exclude that pair; a dash is missing.
