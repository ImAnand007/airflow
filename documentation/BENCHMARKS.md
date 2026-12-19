# Benchmarks

Freefall's task benchmark runs one request and checks the state it leaves on the Mac or in a local
page. `benchmark/tasks.py` holds the runner, the checks and the loader. The checked-in task sets
are:

- `data/eval/agent_tasks.yaml`: public web and macOS tasks.
- `data/eval/web_tasks.yaml`: public browser tasks grouped by kind.
- `data/eval/interface_tasks.yaml`: two tasks for each interface control kind.
- `data/eval/sight_tasks.yaml`: canvas-only pages served from `benchmark/sight/`.
- `data/eval/background_tasks.yaml`: tasks that run while another app stays in front.

This page covers the generated set, its local fixtures, and how to compare runs without leaking a
holdout.

## Point text recognition check

`benchmark.point_ocr` is an optional macOS-only check that the system recogniser reads a rendered
word through `runtime.pointwords`. It draws `Enviar` at 15 points in memory at 2x scale, captures
no screen and uses no network. It is not part of the test suite:

```
.venv/bin/python -m benchmark.point_ocr
```

It exits 0 when the word is read exactly and 1 otherwise.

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
