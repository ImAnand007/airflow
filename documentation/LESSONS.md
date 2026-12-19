# Lessons: failures turned into regression tasks

A lesson turns a failed command into a regression task the benchmark can run again. The whole
flow is local, opt-in and offline.

## Off by default

Lessons stay off until the user turns them on. Nothing is recorded while they are off. Two
controls decide:

- `FREEFALL_LESSONS` in the environment (`1`/`true`/`yes`/`on`, or `0`/`false`/`no`/`off`) wins.
- Otherwise the `lessons` key in the settings file, written by `python -m tools.lessons on` and
  `python -m tools.lessons off`.

With neither set, lessons are off and the agent records nothing. When lessons are on, a failed
command records a lesson automatically, except in a private app or site, while secure input is
active, or where the front place cannot be verified as non-private.

## What a lesson holds

Each record holds a failure code, a language and a date. Its identifier combines the code,
language and UTC timestamp to the second. The codes come from `runtime/lessons.py`:

- `action_refused`: the confirmation gate refused an action.
- `action_stale`: an action line could not run because the screen, element or confirmed action
  changed since it was planned.
- `action_failed`: an action line ended `failed`.
- `command_error`: the planner or another part of the command raised an error.
- `nothing_done`: the command neither acted nor answered.

When a command ends in more than one way at once, a refusal is read first: a gate refusal also
ends the command with an error, and the refusal is the lesson. After a refusal, an error is read
before the action statuses.

A lesson never holds a transcript, a screen, an app, a path, a URL, a label, audio, a credential
or anything else a person said or saw. `runtime/lessons.classify` maps a finished command to one
of the codes above and drops everything else, so what is kept cannot carry the user's words.

## The regression it becomes

The request and the checks of the regression are synthetic, authored by hand in
`data/lessons.yaml`, one template per code, in Spanish and English. They name no app and no
page: the checks stay on the action lines the agent carries out. A template is never collected
from a run.

## Retention, deletion and export

The lessons live in one JSON file on the Mac (`FREEFALL_LESSONS_FILE`, else `lessons.json` in
Freefall's application support folder, `~/Library/Application Support/Freefall/`). At most 200
are kept; the oldest fall off first. Deletion is explicit:

```
python -m tools.lessons list                 # what is kept
python -m tools.lessons forget ID            # drop one
python -m tools.lessons clear                # drop every lesson
```

Export is explicit and offline. It writes the benchmark task file `benchmark/tasks.py` reads,
built from the templates, so the user can run the regressions on their own Mac:

```
python -m tools.lessons export tasks.yaml
python -m tools.lessons export tasks.yaml --check   # validate it with benchmark.tasks
```

Nothing is sent anywhere: no network call, no telemetry, no upload. The export writes a local
file and stops.
