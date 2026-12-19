# Evaluating alternative approaches

The offline tool `benchmark.contenders` compares two or more candidate approaches over the same
tasks. A candidate can be a model, planner, selector or configuration. The tool reads only the
benchmark result files given on the command line. It never touches the screen, the microphone, the
network or a model, and it never prints a task's own text or any other raw field.

For running the benchmark and keeping holdout data separate, see [BENCHMARKS.md](BENCHMARKS.md).
For the owner checklist and metric definitions behind a three-run measurement, see
[VALIDATION.md](VALIDATION.md).

## Compare like with like

- Use the same task set, languages, code, fixtures, app versions and initial state for every
  candidate.
- Run each candidate three times. Rotate the candidate order when runs can affect each other,
  such as shared caches, app state or provider rate limits.
- Save each run to its own output file. Never reuse one run file for two runs or two candidates.
- Keep setup failures separate from agent failures. Repair a broken setup before comparing
  candidates, because a setup failure says nothing about the approach.
- Do not rerun a candidate just to fill in a missing measurement or cost. The report keeps
  unknowns visible so they can be read as missing, not as zero.

## Usage

```
.venv/bin/python -m benchmark.contenders \
  --candidate baseline \
    benchmark/out/baseline.es.run1.json benchmark/out/baseline.es.run2.json \
    benchmark/out/baseline.es.run3.json \
  --candidate variant \
    benchmark/out/variant.es.run1.json benchmark/out/variant.es.run2.json \
    benchmark/out/variant.es.run3.json
```

Each `--candidate` takes a name and exactly three result files, one per run. Give at least two
candidates, with unique names, three different files each, and no file shared between candidates.
The files have the shape `benchmark.comparison_report` reads: a task document (`tasks`) or a
command document (`results`), so the same run files feed both tools. Every candidate must cover the
same tasks by language and id, and each task must appear once in each of its three runs.

## What it prints

- **Header**: the number of shared tasks, candidates and runs, and the latency metric
  (`ms_first_action`, in milliseconds, pooled over scored runs).
- **candidates**: one row per candidate.
  - `stable`: tasks that succeeded in all three runs, over the shared task count.
  - `accuracy`: successful runs over scored runs, rounded to three decimals, or `-` when nothing
    was scored. Unscored runs, such as a run without an outcome or with failed setup, do not
    count.
  - `latency median` and `latency p90`: `ms_first_action` pooled over scored runs that reported
    it, using linear interpolation rounded to 0.1 ms. This is first-action time relative to
    speech end, not completion time (`benchmark/run.py`).
  - `total usd`: the sum of `cost_usd` over scored runs. It is `-` when any scored run did not
    report a cost or when nothing was scored; in that case a note lists the affected candidates.
  - `usd per success`: `total usd` divided by the number of successful runs, or `-` when the total
    cost is unknown or there were no successes.
  - `setup failed`: runs whose setup failed, kept apart from agent failures.
- **paired**: one row per pair of candidates, with wins and losses counted for the first candidate
  of the pair. A task is a win for the first candidate when it succeeded in strictly more of the
  three runs than the other; fewer runs is a loss and the same number is a tie. A task whose setup
  failed in either candidate is not comparable. Every shared task lands in exactly one column.

## Reading the result

- Check `setup failed` and any unknown-cost note before comparing the remaining columns. A
  candidate with failed setup or missing cost is not comparable on those tasks or totals.
- `stable` and paired wins are the clearest signals of repeatable success. A small `accuracy`
  difference over three runs is weak evidence, so do not declare a winner from one run or one
  task.
- Read latency together with success. A low `latency median` for a candidate that fails tasks is
  not faster at finishing work. Check `latency p90` as well as the median to see slow tails.
- `usd per success` uses the costs reported by the runs. Provider prices, cache hits and retries
  can vary, so compare runs made under the same conditions and keep the result files for audit.

## What it refuses

The tool fails closed, exiting non-zero with an error message, when:

- fewer than two candidates are given, or a candidate is not given exactly three files;
- candidate names repeat;
- two of a candidate's runs are the same file, or a file is shared with another candidate;
- a file is unreadable, is not JSON, is neither a task nor a command document, or has invalid rows;
- one run reports a task twice, a task is missing from one of its three runs, or the candidates do
  not cover exactly the same tasks by language and id.

## Privacy and honesty

Task ids are compared but never printed. Only the candidate names you supply, derived counts,
times and costs are printed, never a task's text, transcript or any other field. Every number comes
from the supplied files; nothing is inferred, filled in or shown as zero when missing.
