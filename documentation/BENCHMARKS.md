# Benchmarks

Freefall's task benchmark runs one request and checks the state it leaves on the Mac or in a local
page. `benchmark/tasks.py` holds the runner, the checks and the loader. The checked-in task sets
are:

- `data/eval/agent_tasks.yaml`: public web and macOS tasks.
- `data/eval/web_tasks.yaml`: public browser tasks grouped by kind.
- `data/eval/interface_tasks.yaml`: two tasks for each interface control kind.
- `data/eval/sight_tasks.yaml`: canvas-only pages served from `benchmark/sight/`.
- `data/eval/background_tasks.yaml`: tasks that run while another app stays in front.

This page covers the screen reading checks, the generated set, its local fixtures, and how to
compare runs without leaking a holdout.

## Screen reading checks

`benchmark.macos_vision`, `benchmark.label_matrix` and `benchmark.point_ocr` are optional
macOS-only checks of the local text recogniser. They build synthetic images in memory and pass
them to the system Vision recogniser through `runtime.host.recognition`. None captures the screen,
shows a window, launches an app, records audio, downloads a model, uses the network or performs an
action. They are not part of the pytest suite. Run them from the repository root with the project
interpreter on a Mac with Vision installed.

These checks measure one building block, not task completion, planning or speech. Their numbers
depend on the Mac, macOS version, Vision build, font rendering, flags and run count, so compare
runs made on the same machine and software. Record the command, flags, machine and date alongside
any result, and do not quote a synthetic result as universal OCR accuracy or latency.

### What the runtime uses now

- **Window text (`runtime/vision.py`).** For a window with fewer than six named controls (outside
  a dry run or an isolated sheet or menu scope), or when asked to look, and when no planner
  picture replaces the read, the runtime reads the front window with
  `runtime.host.recognition.read_text`. The default `ui` level runs `fast`, then runs `accurate`
  only when `fast` finds no usable label. The call asks for `es-ES` and `en-US`, a minimum
  confidence of 0.4 and at most 8 words per line. The Vision request disables language correction
  so names and labels are not rewritten. Read text becomes `seen` snapshot elements, up to 120;
  text already named by the tree and repeated reads at the same place are left out.
- **Point clicks and drags (`runtime/pointwords.py`).** Before judging a point action, the runtime
  crops at most 240 by 84 points around the point and reads it with `accurate` directly, with no
  `fast` pass. It keeps every text whose box is within 14 points of the point. If there are no
  words, it falls back to the accessibility name at that point. `runtime/surfacewords.py` also
  reads a page's drawing surface with `accurate` directly.
- **Previously authorized images (`runtime/host/recognition.py: recognize_lines`).** This path
  reads whole lines with `accurate` only, `max_words_per_line=1`, and no fallback pass.

The words read from pixels are untrusted screen content. `seen` elements are omitted from the
form a cloud planner receives (`runtime/axtree.py: serialize(private=True)`). A point click or
drag is judged by `runtime/pointrules.py` using the local read above, or the accessibility name
when there are no words. Unreadable or unnamed points are refused or ask first (a page's own
drawing surface keeps its own rule), a drag is judged at its destination, and a point is read
again after a yes. `runtime/safety.py` still decides confirmation, never a model; the picture
rules for looking at the screen are unchanged.

### `benchmark.macos_vision`

This is the window-level timing check. It draws a deterministic 1512 by 982 point Retina window
(3024 by 1964 pixels at 2x) in memory with eight English and Spanish control labels in SF Pro.
After one warm-up it runs `--runs` measured repetitions (default 10) in two paths:

- **Sequential:** prepare the production picture with `runtime.look._picture` (crop, resize,
  rulers and faint grid, JPEG quality 70), then run OCR.
- **Parallel:** use `runtime.pipeline.overlap` to prepare the picture on a worker while OCR runs
  on the calling thread, matching a picture request.

OCR uses Vision at `es-ES` and `en-US`, minimum confidence 0.4, at most 8 words per line, with
language correction off. The default level is `accurate`, font size 17 points and light
contrast. `--level` selects `fast` or `accurate`; `--font-size` accepts 11 to 40 points; `--dark`
selects dark contrast; `--runs` must be at least 1; `--json` prints the full JSON summary instead
of short text lines.

```
.venv/bin/python -m benchmark.macos_vision
.venv/bin/python -m benchmark.macos_vision --runs 20 --level fast --font-size 13 --dark --json
```

The summary reports matched and missing expected labels, `label_accuracy` on exact labels
(outer spaces stripped, no case or accent folding), whether sequential and parallel OCR found
the same labels, p50 and p95 for both totals, OCR alone and picture preparation, and whether
both paths produced the same picture digest. OCR reads the source synthetic image, not the
compressed picture, and timings exclude capture, permissions, privacy checks, planning and
actions.

### `benchmark.label_matrix`

This check tests label recall across a harder synthetic matrix: 1460 by 1040 points at 2x
(2920 by 2080 pixels), 48 unique labels in 12 rows of four. The rows cover font sizes 12 to 17
points twice, once at normal light contrast and once at mild contrast. Labels cover English and
Spanish, accents, mixed case, short words, multi-word phrases and brand names. It runs one
warm-up then `--runs` measured reads per OCR mode (default 5) on the same in-memory image, using
`accurate` and `fast`, `es-ES` and `en-US`, minimum confidence 0.4 and at most 8 words per line.
It rejects fewer than one run. The command prints one JSON object; `--json` is accepted and the
output format does not change.

```
.venv/bin/python -m benchmark.label_matrix
.venv/bin/python -m benchmark.label_matrix --runs 10
```

Each mode reports `exact_recall`, `folded_recall`, `unexpected_tokens`, `median_ms` and `p95_ms`:

| Field | Meaning |
|---|---|
| `exact_recall` | Fraction of expected labels found as an exact full entry after collapsing whitespace. Case, accents, punctuation and spelling must match. |
| `folded_recall` | Fraction of expected labels matched after `runtime.lang.fold`, which case-folds and removes combining accents. `Si` matches `Sí`; `Gardar` does not match `Guardar`. |
| `unexpected_tokens` | Count of distinct folded word tokens read anywhere in the image that are absent from every expected label token. Repeats count once, so inserted words or new misreadings raise the count. |

Recall compares whole entries, not substrings. `read_text` also emits the individual words of a
short multi-word line; those words do not by themselves satisfy the multi-word entry, though they
do count as recognized tokens. Exact recall can fall while folded recall stays high when Vision
drops accents or changes case. Unexpected tokens help catch over-reading that recall alone would
hide; they are not a per-label false-positive rate.

### `benchmark.point_ocr`

`benchmark.point_ocr` is a smoke check for the point-word path. It draws `Enviar` at 15 points
in memory at 2x scale, centered at point (200, 100) in a 400 by 200 point window, then calls
`runtime.pointwords.words_at` with the `accurate` level and the production point region. It
prints `'Enviar': '<read>'`, exits 0 when the word is read exactly and 1 otherwise. It has no
options, captures no screen and measures no latency.

```
.venv/bin/python -m benchmark.point_ocr
```

### Limits for an actual app

All three checks use clean, generated images with SF Pro, fixed layouts, known font sizes and
known labels. They do not test real app windows, Screen Recording permission, occlusion, window
scaling, transparency, animations, cursor overlap, custom fonts, icons without text, wrapping,
privacy filtering, JPEG artifacts in OCR, or the cost of capture. `macos_vision` covers one font
size and contrast per run and reads eight labels; `label_matrix` covers light contrast only;
`point_ocr` covers one word in one position. Vision also loads on first use, so a single run can
be slower than later ones. These tools are useful for detecting local OCR regressions and
comparing recognition settings under identical conditions, not for certifying an app or claiming
performance on unseen screens.

## The generated set

`benchmark/generate.py` writes a task file in the same YAML format as `agent_tasks.yaml`, so the
normal loader validates and runs it. The input is `data/eval/generator.yaml`: six goals, the local
page each goal uses, five paraphrases per goal per language, and the values the seed may choose
from.

The generator is deterministic. The same seed, input file and code produce a byte-identical task
file. It does not launch an app, open a page, load a model or make a network call. It only reads
YAML and writes YAML.

Each generated task carries:

- a unique id that includes the seed, the goal and the paraphrase number,
- one Spanish and one English request; across a goal's five tasks, each language uses each of its
  five paraphrases once. The Spanish patterns include voseo (`abrí`, `desplegá`, `pasá`) and the
  infinitive form the speech model often writes (`abrir`, `seleccionar`),
- a start line that opens one page under `http://127.0.0.1:4174/local/` with a page seed derived
  from the run seed,
- explicit outcome checks: at least one for the address hash, and at least one for visible text,
  an answer or the action line the agent carried out,
- the goal's tags (`generated`, `interface` and the goal id in the checked-in set), plus
  `seed-<seed>`.

The seed is reported three ways: in the first comment of the file, on the command's report line,
and in every task id and tag.

## Generate and list

Serve the local pages from the same root the sight set uses:

```
.venv/bin/python -m http.server 4174 --bind 127.0.0.1 --directory benchmark/sight
```

Write a file outside the repository, then validate it with the normal loader without running it:

```
.venv/bin/python -m benchmark.generate --seed 20261218 --out /tmp/generated_tasks.yaml
.venv/bin/python -m benchmark.tasks --file /tmp/generated_tasks.yaml --list
```

Run it the same way as any task set:

```
.venv/bin/python -m benchmark.tasks --file /tmp/generated_tasks.yaml --lang es --lang en --verbose
```

If `--seed` is omitted, the generator chooses a random non-negative seed and reports it. Use
`--goals menu,counter` to generate only some goals. Use `--data` to point at another generator
file, for example a private holdout file. `--out -` writes the YAML to standard output.

Generated files are not committed. They are a run artifact, and a holdout file must stay outside
the repository.

## Goals and local fixtures

The generated-set fixtures live in `benchmark/sight/local/`, separate from the canvas-only pages at
the top of `benchmark/sight/`, so the sight page rules stay unchanged. They use real, labelled HTML
controls, so each task exercises the accessibility path rather than the pixels-only path. The menu,
tabs, selection, form and slider pages use `?seed=N` to vary order, selected state or starting
value; the counter always starts at zero. Each page writes what happened into its address hash and
its title.

| Goal | Fixture | Requested outcome | Outcome checks |
|---|---|---|---|
| `menu` | `menu.html` | a menu item chosen | hash `#menu=<menu>&chose=<item>`, status `Chosen: <item>`, a press or open action |
| `tabs` | `tabs.html` | a tab selected and its code read | hash `#tab=<tab>`, panel code in page text and answer |
| `selection` | `selection.html` | a row selected and its number read | hash `#row=<label>`, status `Selected: <label>`, number in answer, a press or open action |
| `slider` | `slider.html` | a value set | hash `#value=<n>` within three of the target, a drag or key action |
| `form` | `form.html` | name and email typed | hash `#name=<name>&email=<email>`, both values in page text, a type action |
| `counter` | `counter.html` | the processing button pressed several times | hash `#count=<n>`, status `Processed: <n>`, number in answer, a press or open action, a step limit of 6 per press (minimum 12) |

The HTML pages use English status labels for both spoken languages. Custom catalogs must still
include the bilingual `status_labels` mappings shown in `data/eval/generator.yaml` for `menu`,
`selection`, `form` and `counter`. Every variation must provide every outcome field used by its
checks and paraphrase templates, including the tab's `fact`.

An already selected tab needs no press. The tab hash, visible code and answer must still agree.
Row and counter answers must contain the requested number as a whole token. The form and counter
hashes must match through the end of the URL, so extra characters fail the check.

The counter button disables itself for 1200 milliseconds on every press, then increments the
count and enables itself again. Presses that arrive while it is disabled are ignored, so the agent
has to wait and look again. The generated time limit allows for every delayed press.

The slider fixture takes `?start=<n>&want=<n>`. The generator starts it at least 37 points away
from the target, so a task cannot pass without moving the control.

## Reproducible comparison

To compare two models or two agents on the same generated set:

1. Choose and record one seed, or a small fixed list of seeds.
2. Generate the same YAML file from the same generator input and fixtures.
3. Run `benchmark.tasks` with the same `--file`, languages and browser on both agents.
4. Compare the saved JSON reports and the per-tag table, not just the total.

Changing the seed changes the paraphrase-to-value pairing but not the goal set. Running the same
seed twice is the check that the comparison is reproducible. Compare the generated files with
`cmp` or a SHA-256 hash before spending time on a run.

## Keeping a holdout separate

The checked-in `generator.yaml` is the development set. A holdout needs its own data:

- Keep the holdout generator file, its seed list, its generated YAML and its reports outside the
  repository. Pass the private file with `--data` and write the output outside the tree.
- Do not tune the fixtures, paraphrases or checks against holdout results. If a holdout task
  exposes a bug, fix the cause and keep the original holdout seed on record for the next run.
- Do not commit a holdout seed, a holdout report or a screenshot from a holdout run. The seed in
  the file header is enough to reproduce the run privately.
- If a holdout seed or file is published, retire it and draw a new one. A leaked holdout stops
  measuring generalization.

The public generator keeps five paraphrases per goal per language. A private holdout can add its
own paraphrases and values in the same schema without changing the code.

## Validation

`tests/test_generate.py` loads the generator input, checks the five paraphrases per goal and
language, generates a file and parses it with `benchmark/tasks.py`, checks unique ids and the seed
tags, and checks local fixture reporting, the slider margin and the counter delay. It never opens a
page, starts an app or touches the network.

## Comparing OpenRouter strategies

The task runner accepts `--routing <strategy>` only with the automatic planner (`--brain auto`, the
default). Each experiment uses the selected OpenRouter account and its saved monthly limit. It
leaves saved choices and learning samples unchanged. Live runs operate the desktop and incur
provider charges. They require a dedicated test session with the enabled OpenRouter account and the
default DeepSeek V4.1 Flash model. The offline tests use fake transports and synthetic snapshots.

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
app versions and initial state for each strategy. Rotate the strategy order, repeat three times and
keep setup failures separate. For each language, the runner writes a separate
`routing-<strategy>-<timestamp>.<language>.json` file. A complete experiment has 28 tasks, two
languages, seven strategies and three repetitions (1,176 attempts). A test of the routing decision
alone cannot establish completion or cost.

Compare saved reports offline, passing the strategy recorded by the task runner as each group name.
For example, from the repository root with three reports per language for each strategy, run the
following command. Use a separate folder per experiment to avoid mixing different builds.

```sh
.venv/bin/python -m benchmark.routing --baseline flash \
  --configuration flash benchmark/out/routing-flash-*.json \
  --configuration routed benchmark/out/routing-routed-*.json
```

The comparison requires matching task IDs and tags, at least two runs per language and equal
repeat counts. It reports first-action and completion latency, steps, ineffective actions,
confirmations, false activations, cloud calls and cost per success including failed attempts.
A win means more successes for a task in one language across the repeats. Setup failures exclude
that pair. A dash denotes missing measurements or an undefined ratio.
