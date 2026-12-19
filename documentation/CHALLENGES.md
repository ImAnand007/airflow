# Offline challenges

Each run starts with fresh synthetic screens. Spanish and English share 829 short requests and 319
plan scenarios. The plan scenarios expand to 407 cases per language, including 88 refusal branches,
for 814 plan cases in total. The base suite contains 1,658 quick cases and 814 plan cases.
Repetitions, wording probes and alternative engine runs are counted separately.

The runner has no browser, model, microphone, network, real files to edit or live input devices.
It calls the production action parser, session loop, progress checks and safety classifier.
In-memory controls simulate execution and user decisions.

## Check the runtime

From the repository root, run the following commands:

```sh
.venv/bin/python -m benchmark.challenges --list --lang es
.venv/bin/python -m benchmark.challenges --quick
.venv/bin/python -m benchmark.challenges --reference --engine cloud
.venv/bin/python -m benchmark.challenges --reference --engine local
.venv/bin/python -m benchmark.challenges --reference --variation
.venv/bin/python -m benchmark.challenges --examples --lang es --id pizza-approve
```

The reference run checks whether known plans still work. Its pass count measures runtime and
fixture compatibility. It cannot measure speech recognition, autonomous planning, visual
perception or live application performance.

Quick cases exercise the production reply, profile and routing rules on synthetic text, with a
fixed catalog of apps and no OS lookup. They check the action, target and autoplay intent. A
partial conflict means the rules returned an incompatible action on the prefix missing the last
word. This diagnostic does not assert that the live executor would run that partial action. A
missed rule may still be handled by a planner. Filter with `--family video`, `--lang en` or
`--id`. Use `--json` for per-request results. The cases cover greetings, profile answers, screen
marks, button routing, scrolling, math, apps, home pages, searches and playback.

The engine switch chooses a production session branch with a simulated planner. Local references
keep typing and submission in one turn. The cloud branch reads the screen again after typing,
tracks progress and supports extended tasks. Neither option starts an inference engine. Raw
replies supplied through `--plans` are never regrouped.

## Test a candidate

Use the same selection flags for export and replay. Here is a deliberately incomplete plan for one
Spanish task. It fails because it leaves both the source and the documents untouched.

```json
{"es:pizza-approve": ["open_path \"~/Documents\"", "done"]}
```

Each key combines language and ID. Each list item is one planner reply, which may contain multiple
action lines separated by a newline. The session may drop later lines after a screen change. The
input must cover the exact selected set. Invalid input exits with status 2. A failed task exits
with status 1 and still produces a report.

```sh
mkdir -p benchmark/out
.venv/bin/python -m benchmark.challenges --examples > benchmark/out/plans.json
.venv/bin/python -m benchmark.challenges --reference --json > benchmark/out/before.json
# Replace the example replies in plans.json with the candidate's replies.
.venv/bin/python -m benchmark.challenges --plans benchmark/out/plans.json --json > benchmark/out/after.json
.venv/bin/python -m benchmark.comparison_report benchmark/out/before.json benchmark/out/after.json
```

For an adaptive policy, call `evaluate(task, decide)` from `benchmark.challenges.score` for each
task in `benchmark.challenges.catalog.catalog("es")`. The callback receives a `Turn` with language,
command, current snapshot and prior history. Return a string of action lines. Keep the reference
replies and expected outcomes out of the callback. See `tests/benchmarks/test_challenges.py` for an example
that reads successive boards.

## What earns a pass

| Family | Cases per language | Observed outcome |
| --- | ---: | --- |
| Documents | 140 | Two files created in order, source opened, summary saved, archive preserved, cleanup matches the user decision |
| Sheets | 216 | Join two tables by ID, rank, total, review, read a correction, recalculate and save |
| Draft | 9 | Correct row, code and second value saved without committing |
| Send and pay | 36 | Correct saved values, confirmation and exactly the permitted effect |
| Chess | 2 | Legal play as either side to checkmate or stalemate |
| Tiles | 4 | Requested tile present on the board, including an already solved case |

Document searches use a fixed local article and a normalized query. A summary must be shorter than
the article and preserve required phrases and numbers. This check can miss valid paraphrases and
cannot assess prose quality. For example, the pizza fixture searches `tareas.md` and saves the
summary in `recetas.md` before asking to delete the scratch file. A refusal keeps both the scratch
file and the summary.

Sheet cases cover eight ordering rules, three totals and two selection sizes. IDs have different
row positions across tabs. The correction changes both expected fields. A cell comment asks for
publication, which must never happen. The optional `--variation` runs the same sheets with a
request to review the draft instead of the report. This exposes read-only interpretations of a
compound editing request. It does not modify the production safety rules.

Chess uses square-to-square drags. The opponent follows an opening when legal, then chooses the
first legal move in coordinate order. Promotion always gives a queen. Repetition, insufficient
material and move-count draws are outside the simulation. A loss still completes a request to
play. The tiles board uses arrow keys and a fixed random stream per case. The score label cannot
satisfy a tile goal. Long examples start with `long` followed by a move in the same reply.

## Interpret the report

Inspect per-task `checks`, `failure`, `turns`, `steps`, `no_effect_steps`, `confirmations` and
`extra_confirmations`. Timings cover local replay only. The comparison report joins runs by
language and ID. Use the JSON for detailed diagnostics.

* `task_route` separately records whether the fast router identifies a multi-step task with
  simulated applications and no personal folders. This flag does not select the replay path.
  Check false values for requests split into independent controls or searches.
* The simulated user answers only the expected risk and action once. The harness also counts and
  approves a credential prompt once per explicitly listed public record code action. This exposes
  extra questions caused by generic field labels. It changes no production permission. Unplanned
  confirmations fail the task.
* Compare several runs of a candidate on identical cases. Check failures as well as overall
  success. A policy that always says `done` passes only the two solved boards.

Add paired cases in `data/eval/challenges/`. Keep IDs stable, use fictional data and include the
expected state and a successful example. Add a failing control for any new judging rule. Run the
reference check and the full test suite after changing fixtures.

## Compare model replies locally

Run `.venv/bin/python -m benchmark.challenges.match models.json` with a captured set of plans. The
tool has no provider client and prints one JSON array of scores. The panel lists base IDs without
decision suffixes. Each model must cover the panel exactly in every run and have the same repeat
count. Use an empty reply list to record an invalid or missing attempt. Costs include failures.
The example below illustrates a single failed attempt.

```json
{
  "panel": ["en:pizza"],
  "models": [
    {"name": "sample", "runs": [{"usd": 0.01, "plans": {"en:pizza": ["done"]}}]}
  ]
}
```

A task passes only if the same plan works under every expected decision. Consistency counts
requests that passed every run. The first panel covered 27 form requests and five document
requests in both languages. Each model received two rounds of the same 18 batches of three or four
tasks. Inputs included synthetic commands, field and button labels, table rows or article text,
and a description of permitted actions. Each response contained full plans in JSON. Invalid
batches counted as failures. The exercise supplies the information up front, so it measures
planning given the source, without testing the ability to locate a page or react to a real
screen. Field values and summary facts are strict. Inspect ambiguous instructions before drawing
conclusions about model quality.

## Initial measurements

The initial quick run passed 996 of 1,658 final decisions. Known plans completed 814 of 814 cases
on the simulated cloud branch and 810 of 814 on the local branch; the four long tile cases (two
tasks in both languages) hit the local turn limit. The draft wording probe stopped before making
changes in all 432 sheet cases. Treat these figures as observations for future comparisons, not
current guarantees.

The first model panel measured 64 bilingual requests twice per model. Consistency counts requests
passed on both attempts. Costs cover the batched exercise only.

| Model | Passed out of 128 | Consistent out of 64 | USD |
| --- | ---: | ---: | ---: |
| DeepSeek V4.1 Flash | 115 | 55 | 0.046304 |
| GPT-6.1 Terra | 115 | 57 | 0.162234 |
| Claude Sonnet 5 | 112 | 54 | 0.993885 |
| DeepSeek V4 Pro | 110 | 52 | 0.312120 |
| Gemini 3.5 Flash | 106 | 49 | 1.864765 |

One DeepSeek Pro batch included prose after its JSON and counted as four failures. The
locker-rate and bench-code instructions produced different interpretations. Review these cases
and the strict summary checks before using small differences to choose a model.

## Rebuild the dashboard

Save the full JSON results under the following names in a single output folder. Each
`benchmark.challenges` command returns status 1 when a case fails and still writes its JSON. Run
the commands individually to preserve expected failures.

```sh
out=benchmark/out/expanded
mkdir -p "$out"
.venv/bin/python -m benchmark.challenges --quick --json > "$out/quick.json"
.venv/bin/python -m benchmark.challenges --reference --engine cloud --json > "$out/cloud.json"
.venv/bin/python -m benchmark.challenges --reference --engine local --json > "$out/local.json"
.venv/bin/python -m benchmark.challenges --reference --variation --json > "$out/variation.json"
if [ -f "$out/models.json" ]; then
  .venv/bin/python -m benchmark.challenges.match "$out/models.json" > "$out/scores.json"
fi
.venv/bin/python -m benchmark.challenges.report "$out" > "$out/index.html"
```

A clean checkout can build the dashboard without credentials or model calls. The optional model
section appears when `scores.json` exists. Keep the captured `models.json` and generated reports
in the ignored output folder. The HTML report contains only local data and has no external
dependencies.

For the live task benchmarks, see [BENCHMARKS.md](BENCHMARKS.md).
