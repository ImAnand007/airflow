# Checking results with a fast model

Airflow can ask a small model a typed question about the screen, with a time limit and a
deterministic local answer when the model is too slow or unavailable. It is on by default.

## Questions

The judge asks one of a fixed set of questions (`runtime/judge/questions.py`, instructions in
`data/prompts/judge.yaml`):

| Question | What it asks |
| --- | --- |
| `task_done` | Whether the whole task the person asked for is finished. |
| `step_done` | Whether the last step had the effect it was meant to have. |
| `addressed` | Whether a sentence is spoken to the agent. |
| `intent_complete` | Whether what the person asked for has been carried out. |
| `outcome` | Whether a request that opened a page of results wants more than the page: a choice, a recommendation, a comparison or an answer. |
| `risk` | A risk level for a described step. |
| `target` | Which of several options a step should act on. |

The session loop uses `task_done` for the completion check and the early completion check. The
always-listening path asks `addressed` to decide whether an
unmatched sentence was spoken to the agent (`runtime/addressing.py`), and the rules ask `outcome`
while a search opens its page, so a request for more than the page continues as a cloud task
(`runtime/outcome.py`). The other questions are built and tested but not asked by the session loop.

## Model and fallback

The judge is built from the session's planner (`runtime/judge/factory.py`), through the routed
planner on the account's fast model, so a question is answered by the model a command would use. A
`judge.model` may name another model as a `vendor:model` spec. The judge's request follows the same
option rules as the planner (`runtime/judge/client.py`): it omits a temperature the model rejects,
sends reasoning the way that model takes it, and asks for a reply budget the model's reasoning
fits in. A planner that does not see content (`cloud_sees: controls`) is never
asked, and a disabled judge stays entirely local. When the model does not answer in time or fails,
the local judge answers with a fixed rule (`runtime/judge/local.py`); a local answer is treated as
no answer, never as a verdict, and each fallback is counted with its reason (`judge_fallbacks`). A
change to the saved judge settings (on or off, another model) applies to the next question without
a relaunch (`runtime/judging/desk.py`).

## Time limit and thresholds

- `judge.timeout_ms` (1500) bounds one question; past it the local judge answers.
- `judge.done_timeout_ms` (4000) is the longer limit for the completion check.
- `judge.done_threshold` (0.7): at or above it a declared `done` is accepted.
- `judge.not_done_threshold` (0.3): at or below it the judge is sure the request is not finished
  and sends the `done` back once; between the two thresholds the planner's `done` is accepted. A
  `done` the planner repeats after that one objection, with no new action in between, finishes the
  request: the judge advises and never holds a task (`runtime/judging/completion.py`). The report
  counts `judge_objections` and `judge_overruled`.
- `judge.early_done_threshold` (0.9): at or above it the task is taken as finished while the
  planner works on the next round.
- `judge.addressed_threshold` (0.5): at or above it an unmatched sentence is taken as spoken to the
  agent in always-listening mode.
- `judge.outcome_threshold` (0.5): at or above it a request that opened a page of results continues
  as a cloud task.

## Where it runs

- **Completion check** (`runtime/judging/completion.py`): when the planner declares `done` and no
  visible goal can verify it, the judge is asked whether the task is finished; below the threshold
  the task gets another turn with a note that the screen does not show it completed, and with the part
  that the judge named as not done when it named one (`task_done_missing`, one line of 160 characters
  at most).
- **Early completion** (`runtime/judging/early.py`): after a round that acted, the question runs on
  its own thread while the planner works on the next round; a yes ends the task early. An answer
  that opens the planner's reply is told first, and the check is waited for when it is still in
  flight. A request to be told something, or a question, that has no answer yet is not ended before
  one, unless the planner itself says `done` (`runtime/asking.py`). A question that only says what to
  open, search or play is not waited for. When the planner's reply is only
  `done`, the completion check uses this answer, waiting for it if it is still in flight, instead of
  asking again. It asks a new question when an action ran since, when the screen read or its picture
  is another one, or when the early question failed or ran late.
- **Outcome** (`runtime/outcome.py`): a search the rules resolved opens its page at once, and in
  parallel the judge is asked whether the request wants more than the page; at or above the
  threshold the request continues as a cloud task.
- **Addressed** (`runtime/addressing.py`): in always-listening mode an unmatched sentence is acted
  on only when the judge says it was spoken to the agent.

Evidence is the request, up to 20 recent action lines, the rendered screen and the turn's picture
when there is one, fenced as untrusted data (`data/prompts/judge.txt`). Each of the last eight lines
says what it changed as read on the Mac: what is no longer shown, what it brought up, or that
nothing changed (`runtime/progress/receipts.py`). A menu, a sheet or a dialog that opens only
covers the window: once it closes, the window is compared with how it was before. What the
planner answers is never part of it.
`outcome` and `addressed` get only what was said. See
[PRIVACY.md](PRIVACY.md#what-can-leave-and-when) for where it goes. The judge cost is kept in the
session report as `judge_calls`, `judge_ms` and `judge_fallbacks`.

## Not verified live

The judge, its questions, the local fallback and the thresholds are implemented and unit tested
with fakes. They have not been verified against the live services, and the thresholds are defaults
to measure.
