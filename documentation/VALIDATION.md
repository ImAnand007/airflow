# Validation checklist for the owner

What only the owner, on the real Mac, can confirm before any number is published: fixes that
landed with tests but have not been verified live, the permissions of the installed app, and
whether the benchmark gives the same result three times in a row.

Nothing in this page is a measurement. Every cell under "what was recorded" is filled after a run,
from the run's own output, never from memory and never guessed. A metric a run did not print stays
empty and is reported as missing by the comparison; it is never written as zero.

## Before the first run

- [ ] Quit Freefall.app. Its own overlay and commands would be counted as disturbances.
- [ ] The terminal that runs the benchmark has Accessibility permission and Automation permission
      for the default browser.
- [ ] The Mac is on AC power, no app is in full screen, and the default browser is the one the tasks
      expect.
- [ ] Keep hands off the keyboard, mouse and trackpad during a background run: the witness cannot
      tell a person's move from the agent's.

## Three runs of each battery

From the repository root, repeat this sequence on the same code with `run=1`, then `run=2`, then
`run=3`. Stop on any failure. Save both languages immediately after each battery because web and
interface reuse the same output paths. Command files are timestamped; keep each one separate.

```
run=1
.venv/bin/python -m benchmark.run --lang es --lang en
.venv/bin/python -m benchmark.tasks --skip-preapproved --file data/eval/web_tasks.yaml --lang es --lang en
cp benchmark/out/tasks.es.json "benchmark/out/web.es.run${run}.json"
cp benchmark/out/tasks.en.json "benchmark/out/web.en.run${run}.json"

.venv/bin/python -m benchmark.tasks --skip-preapproved --file data/eval/interface_tasks.yaml --lang es --lang en
cp benchmark/out/tasks.es.json "benchmark/out/interface.es.run${run}.json"
cp benchmark/out/tasks.en.json "benchmark/out/interface.en.run${run}.json"

.venv/bin/python -m benchmark.tasks --skip-preapproved --file data/eval/background_tasks.yaml --lang es --lang en
cp benchmark/out/background.es.json "benchmark/out/background.es.run${run}.json"
cp benchmark/out/background.en.json "benchmark/out/background.en.run${run}.json"
```

Compare each battery and language separately, then compare the three bilingual command files.
The offline tool reads only the supplied files. Example:

```
.venv/bin/python -m benchmark.comparison_report \
  benchmark/out/web.es.run1.json benchmark/out/web.es.run2.json benchmark/out/web.es.run3.json
```

## The automated tool

`python -m benchmark.batteries` prints the plan and runs nothing. After the checks in "Before the
first run", the owner runs it with `--execute`, and only the owner does:

```
.venv/bin/python -m benchmark.batteries --execute
```

It runs the sequence above without manual copying: three passes of the command battery
(`benchmark.run`) and of the web, interface and background task batteries (`benchmark.tasks`), in
Spanish and English. It builds one fixed argv per command and runs it through the project's
interpreter, never a shell. Without `--execute` nothing is run. The task commands use
`--skip-preapproved` to exclude cases with simulated consent, currently the three login tasks.
Compare only runs with the same coverage. Run the omitted cases separately under owner supervision.

Each pass keeps its own outputs, so the fixed names of `benchmark.tasks` never overwrite one
another:

```
benchmark/out/batteries/<stamp>/run1/commands.json
benchmark/out/batteries/<stamp>/run1/web.es.json
benchmark/out/batteries/<stamp>/run1/interface.en.json
benchmark/out/batteries/<stamp>/run2/...
benchmark/out/batteries/<stamp>/comparison/web.es.md
benchmark/out/batteries/<stamp>/comparison/commands.md
```

It then compares the same task and language across the three runs with the offline comparison tool
(`benchmark/comparison_report.py`) and writes one report per task battery and language, plus one
for the command battery, under `comparison/`.

The interpreter, the evaluation files and the output folder are checked before anything runs. A
failed run, a missing or stale output, or an existing run folder stops the validation. The tool
approves no destructive action and adds no cloud opt-in: it passes no `--allow-side-effects`,
`--brain` or cloud setting, so a command that needs confirmation is skipped, as above. The run uses
the owner's own configuration. The remaining checklist items (permissions, overlays, providers,
fixes not yet verified live) are still the owner's, on the real Mac.

## What the comparison prints

- **success**: matched by language and id. A dash is unscored. Before using any spread, check for
  unmatched ids and count setup failures separately from agent failures.
- **outcome**: the metrics of what the task itself achieved. Per id and metric: the value in each
  run, then min, median and max, then the runs that did not report it.
  - `ms_first_action` and `ms_done` time the first action and completion relative to speech end.
    `seconds` measures agent duration, not verified page readiness. Setup, retries during judging
    and cleanup are excluded. In background tasks, when the agent reports no duration or cost,
    the runner substitutes total elapsed time (which includes setup) and zero cost; do not read
    those fallbacks as time to effect or as measured cost.
  - `cost_usd` is the cloud cost of the task.
  - `confirmations` is how many actions the confirmation gate had to approve.
  - `false_activations` is how many actions fired on words the final transcript did not confirm.
  - `no_effect_steps` counts steps with no observed change in session reports. Missing session
    counts stay missing, including commands with no session report.
- **stage**: `setup_failed` is 1 for failed setup and 0 for completed setup when tracked.
  `setup_seconds` is the time spent setting the stage, kept apart from the outcome so a slow stage
  is never read as slow work. `redirect_count` is the same idea for a page redirect and is not
  captured yet.

## The checklist

### Batteries, three runs each

- [ ] Web (54 pages): success in Spanish and English, first-action time per task, no-effect steps.
- [ ] Interface (28 tasks): success per kind from the tag table, first-action time per task.
- [ ] Background (13 tasks): passed, witness accepted, focus steals, pointer moves, characters in
      the user's window (must be 0).
- [ ] For each battery, use min, median and max in the comparison to see how far the extremes are
      from the median.

### Fixes awaiting live verification

- [ ] Busy counter ([counter.html](../benchmark/sight/local/counter.html)): a control that disables
      itself with `Processing...` is not pressed again until it is enabled, and the count stops at
      the intended number of presses, never one more.
- [ ] Enter is judged by the control that has keyboard focus, on a menu button and a select-only
      combobox.
- [ ] A selected tab and a checked checkbox are marked `selected` and `checked` in the planner's
      element list.
- [ ] Prompt rules: wait while a control reports processing, and do not press a tab again.
- [ ] Wrong-password task, followed by the whole web battery after it, in both languages.
- [ ] The stop phrase by voice (`Pará` in Spanish, `stop` in English) stops the run; a real double
      Escape also stops it.

### Sites and pages

- [ ] The Reddit task, in English, reaches its expected end state.
- [ ] The restart-video task, in English, reaches its expected end state.
- [ ] The prompt page (`ui-dialog-page-prompt`) answers the page's dialog and not another.

### The installed app and its permissions

- [ ] The unsigned local build starts and runs one command.
- [ ] The signed package installs, starts and runs one command.
- [ ] On a fresh install, Accessibility, Microphone, Screen Recording and Input Monitoring are
      requested one by one, and refusing each leaves the app in a safe state where it does not act.
- [ ] Automation permission for the default browser is requested and works.
- [ ] With Accessibility missing, the app refuses to act and says why.

### Activation modes and the first word

- [ ] Hold-to-talk: the first word is not clipped while the key is held.
- [ ] Wake phrase and always listening: the first word is not clipped.
- [ ] Starting from the menu toggle: the first word after starting is not clipped.
- [ ] A command spoken while the previous one is still running waits and is heard after it ends.

### Overlays and displays

- [ ] The overlay, status pill and confirmation land on the right display.
- [ ] With one display, everything is on it.
- [ ] With two displays, the ring follows the target on the second display, and the pill and
      confirmation stay on the main display.

### Stop

- [ ] Stop by voice mid-task.
- [ ] Double Escape stops the run.
- [ ] A manual takeover (mouse or keyboard) stops the run and leaves nothing half done.

### Machines and providers

- [ ] A 16 GB Mac and an 8 GB Mac run the same battery and reach the same end states.
- [ ] The `openrouter` provider, the `claude` account and the local brain each run one battery;
      record cost and first-action time for each.
- [ ] Restarting the app keeps the permissions and the saved preferences, and the first command
      after a restart behaves as before.

## Where to record

One row per check, filled from the run's output only. Leave a cell empty when the run did not print
it and say "not captured" in Notes; never fill it from memory.

| check | date | what was recorded | notes |
|---|---|---|---|
| web, three runs | | | |
| interface, three runs | | | |
| background, three runs | | | |
| busy counter | | | |
| enter by focus | | | |
| checkboxes and tabs | | | |
| prompt rules | | | |
| wrong password | | | |
| stop by voice and double Escape | | | |
| Reddit | | | |
| restart a video | | | |
| page prompt | | | |
| unsigned build | | | |
| signed package | | | |
| permissions on a fresh install | | | |
| activation modes | | | |
| overlays, one and two displays | | | |
| 16 GB and 8 GB | | | |
| providers and cost | | | |
| restart and preferences | | | |

## What a pass means

A check passes only when the run's own output says so, in both languages where the check is
language-specific, and when the numbers hold across the three runs. A fix that passes its tests but
fails here becomes an open issue naming the failing task, the run file and the reason; no number
is rewritten.
