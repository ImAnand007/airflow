# Benchmarks
Freefall's task benchmark runs one request and checks the state it leaves on the Mac or in a local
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
`tests/test_generate.py` loads generator input, checks five paraphrases per goal and language,
generates and parses a file with `benchmark/tasks.py`, and checks unique ids, seed tags, fixture
reporting, slider margin and counter delay, with no page, app or network use.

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
