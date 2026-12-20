# Checking results with a fast model

Freefall can ask a small model a typed question about the screen, with a time limit and a
deterministic local answer when the model is too slow or unavailable. It is on by default.

## Questions

The judge asks one of a fixed set of questions (`runtime/judge/questions.py`, instructions in
`data/prompts/judge.yaml`):

| Question | What it asks |
| --- | --- |
| `task_done` | Whether the whole task the person asked for is finished. |
| `step_done` | Whether the last step had the effect it was meant to have. |
| `needs_replan` | Whether what is on screen makes the current plan stale. |
| `addressed` | Whether a sentence is spoken to the agent. |
| `intent_complete` | Whether what the person asked for has been carried out. |
| `risk` | A risk level for a described step. |
| `target` | Which of several options a step should act on. |

The session loop uses `task_done` for the completion check and the early completion check, and
`needs_replan` for the replan check. The other questions are built and tested but not yet asked by
the session loop.

## Model and fallback

The judge is built from the session's planner (`runtime/judge/factory.py`). By default it reuses
the planner's own model (`judge.model` is empty); `judge.model` may name another model as a
`vendor:model` spec. A planner that does not see content (a private planner, `cloud_sees:
controls`) is never asked, and a disabled judge stays entirely local. When the model does not
answer in time or fails, the local judge answers with a fixed rule (`runtime/judge/local.py`); a
local answer is treated as no answer, never as a verdict.

## Time limit and thresholds

- `judge.timeout_ms` (400) bounds one question; past it the local judge answers.
- `judge.done_timeout_ms` (2500) is the longer limit for the completion check.
- `judge.done_threshold` (0.7): at or above it a declared `done` is accepted.
- `judge.early_done_threshold` (0.9): at or above it the task is taken as finished while the
  planner works on the next round.
- `judge.replan_threshold` (0.6): at or above it an unexpected change asks for a new plan.

## Where it runs

- **Completion check** (`runtime/judging/completion.py`): when the planner declares `done` and no
  visible goal can verify it, the judge is asked whether the task is finished; below the threshold
  the task gets another turn with a note that the screen does not show it completed.
- **Early completion** (`runtime/judging/early.py`): after a round that acted, the question runs on
  its own thread while the planner works on the next round; a yes ends the task early.
- **Replan check** (`runtime/judging/staleness.py`): when the screen changes in a way the plan does
  not explain, the judge is asked whether a new plan is needed.

Evidence is the rendered screen, fenced as untrusted data (`data/prompts/judge.txt`). The judge
cost is kept in the session report as `judge_calls` and `judge_ms`.

## Not verified live

The judge, its questions, the local fallback and the thresholds are implemented and unit tested
with fakes. They have not been verified against the live services, and the thresholds are defaults
to measure.
