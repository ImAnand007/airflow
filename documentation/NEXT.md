# Freefall status snapshot (18 December 2026)

These historical measurements, open issues and evaluation notes describe the project on
18 December 2026. Later changes can affect every result. Use the [roadmap](ROADMAP.md) for
priorities and the [validation checklist](VALIDATION.md) before publishing new measurements.

## Since the snapshot (20 December 2026)

The code changed after this snapshot. The following is in the tree now and still needs a live run
on the Mac before any number is published:

- **Looking is on and takes a picture on every turn** (`data/fast.yaml: look.enabled`,
  `look.always`). With `look.strict` off, the private app and site check, the sensitive content
  check and the on-picture text check do not block a capture; the exact process, window and
  document are still verified, and cloud planning is still a separate consent. `look.strict: true`
  restores the previous gates. See [LATENCY.md](LATENCY.md).
- **Frames** (`runtime/frames/`): one capture is downscaled and JPEG-encoded once; an unchanged
  window is not encoded again until the heartbeat, and a small change is skipped. Checked by
  `tools/checks/frames.py`.
- **The judge** (`runtime/judge/`, `runtime/judging/`): typed questions with a time limit and a
  deterministic local fallback, for completion, early completion and replanning. See
  [JUDGE.md](JUDGE.md).
- **The model vendor registry** (`data/providers.yaml`, `runtime/providers/`): every vendor in one
  file, discovery, the native Anthropic Messages wire and request quirks. Only OpenRouter, the
  `claude` CLI and the `codex` CLI have recorded measurements.
- **Background work is on by default** (`background.enabled: true`): actions are delivered inside
  the target process, accessibility first, then events to that process, with read-back.
- **A live conversation** (`runtime/realtime/`): a spoken conversation with a live model, Gemini
  Live and OpenAI Realtime backends, barge-in and tools. See [CONVERSATION.md](CONVERSATION.md).
- **Spoken output** (`runtime/host/speech.py`, `runtime/speak.py`, the host `Voice` capability):
  the live conversation plays the model's audio; the answer-reading path is implemented and unit
  tested but not yet wired into the command loop.
- **Guide mode** (`runtime/guide/`, `data/prompts/guide.txt`): the policy, request detection, step
  numbering and prompt exist; the `mode` setting is sent by the client but the voice loop does not
  yet enforce it.
- **App notes** (`runtime/appnotes/`): standing per-app preferences the planner follows.
- **An MCP server** (`runtime/mcp/`, [MCP.md](MCP.md)): another agent can observe, run a task, send
  action lines and stop.
- **A capture self-test** (`runtime/captureprobe.py`, `python -m runtime --doctor`) and an offline
  speed benchmark (`benchmark/speed/`, see [BENCHMARKS.md](BENCHMARKS.md)).
- **Language packs** carry `guide`, `activity`, `realtime` and `warnings` blocks in every language.
- **Open-ended activities route as long tasks** (`runtime/routing.py: activity_like`).

The fixes and open questions recorded below still stand unless they name one of these.

## Baseline measurements

Measured on 18 December 2026 on an M3 Pro with Chrome as the default browser, outside full screen,
using one Spanish voice for the spoken command set unless noted. Rows marked typed or synthetic
voice did not use live human speech; the repeat run stopped on a scripted stop signal. Documented
measurements appear in [CHANGELOG.md](CHANGELOG.md), [ROADMAP.md](ROADMAP.md),
[RESEARCH.md](RESEARCH.md) and [DECISIONS.md](DECISIONS.md).

| Battery | Result | Time |
|---|---|---|
| 50 spoken commands (single voice, Spanish) | 49/50; 50% with no model; 8% used the planner | first action median 191 ms, p90 414 ms |
| App tasks (36) | Spanish 35/36, English 36/36 | median 3.0 s |
| Web tasks (54) | Spanish 53/54, English 51/54 | medians 2.4 s and 2.2 s |
| Vision tasks with looking on (36, non-default setting) | Spanish 33/36, English 32/36 | median 1.3 s |
| Clicking a drawn button, typed (10) | 10/10 | 214 ms |
| Clicking a drawn icon, spoken with synthetic voice (15) | 12/15 (three misheard) | 1.05 to 1.17 s |
| Hard interfaces (28, Spanish) | 9, 12, 8 and 12 across four runs of the same code | median 3.5 to 3.9 s |
| Background (13, Spanish) | 11/13 with Finder tasks before browser tasks; 9/13 in original order | median 0.9 s |
| Local selector decision | 100.7 ms (56% reading the prompt, 39% writing the answer) | - |
| Repeat until told to stop | 5 scrolls in 5.1 s, stopped by a scripted stop signal | - |

The vision battery used the non-default looking setting, and interface results varied by several
tasks on identical code. These numbers are a baseline, not release evidence.

## Fixes awaiting live verification

As of 18 December 2026, these fixes had automated checks using fakes and simulated windows, not a
live run. Live verification on the real Mac is covered by [VALIDATION.md](VALIDATION.md).

1. **Busy control** (`runtime/session.py: _once_it_answers`): after pressing a control that becomes
   disabled, the next read waits for it to return. The reported failure was a counter that reached
   13 instead of 12. Fixture: `benchmark/sight/local/counter.html`, described in
   [BENCHMARKS.md](BENCHMARKS.md).
2. **Enter judged by the control that has keyboard focus** (`runtime/executor.py: _with_the_focus`).
   Covered cases: `ui-menu-button` and `ui-combobox-select-only`.
3. **Selected tab and checked checkbox in the planner's list** (`runtime/controls.py: is_on`,
   re-exported by `runtime/axtree.py`). Covered cases: `ui-tabs-page` and `ui-tabs-window`.
4. **New prompt rules** at that date: wait while something is processing; do not press a tab again.
5. **Wrong-password task**: passed on its own in Spanish and English; the whole web battery after it
   was still pending.
6. **Spoken stop** (for example "Pará", detected by `runtime/hush.py` from the language packs) and
   **real double Escape** had not been tested with a microphone or keyboard. The repetition run
   stopped on the stop signal triggered from a script; a scripted double Escape did not stop a
   repetition.

## Implementation status and remaining evidence

| Area | Implemented in this tree | Evidence still required |
|---|---|---|
| Selection and safety | Selection and destination checks, emergency guard health, negation handling, confirmation tests. | Verify intervention, double Escape, denied actions and false prompts on the installed app. |
| Privacy and pictures | Consent copy, exact window capture, a picture on every turn with `look.strict` off, and a picture allowance that follows the round budget. | Check permission revocation and tab switches in a real browser. A stalled request cannot enable pictures. Cloud access and pictures remain separate choices. A picture, custom system instruction or conversation history cannot move to a backup account on quota failure ([INTELLIGENCE.md](INTELLIGENCE.md)). |
| Progress and long tasks | Observe effects and goals, stop cycles, bound time and cost, report progress and repetitions. Progress checks distinguish ineffective actions from a new window, document creation or visible content change. | Validate delayed results, repeated actions, cancellation and partial results. Check consecutive long phases, double Escape, cancellation during a prompt and confirmation on unknown destructive targets. |
| Answers and input | Written answers shown in the overlay, visible controls, active keyboard layout, fullscreen guard, vocabulary and scoped references. Enter can proceed in a verified search combo box; sensitive and ambiguous cases still confirm. Name corrections use visible evidence and avoid ambiguous matches. | Try the installed overlay, several layouts, ambiguous names, partial speech, bilingual speech, recipients and dictation. Count unnecessary prompts and missed risks on real forms. Confirm text responses appear in the overlay without speech. |
| Evidence and drafts | Screen evidence, separate advice from actions and protect draft comments. | Check unsupported answers, rejected guesses and posting consent on real pages. |
| Controls, drawn targets and list progress | Runtime checks changes in fields, menus, choices and numeric controls. Drawn targets use geometry and orientation checks for boards and sliders. List progress tracks distinct visible labels and forward scrolling. | Verify controls in native apps and web pages. Test rotated boards, scaling, ambiguous labels, delayed loads and duplicate labels, which can represent different rows. |
| Plan memory | Policy version 2 checks the originating app, place, allowed actions and a 30-day lifetime; older entries are ignored. | Measure useful reuse and false matches across apps. |
| Accessibility and background | Additional accessibility roles, drag and installation safeguards, visual grounding and background editing. Background actions check per-app support and focus handoff. | Repeat app-specific workflows including menu, date, TextEdit, board, Finder and Chrome cases. Support depends on exposed controls and observable results. Repeat [BACKGROUND_TESTING.md](BACKGROUND_TESTING.md) in both app orders. |
| Planner routing | The default OpenRouter planner (DeepSeek V4.1 Flash) switches once to DeepSeek V4 Pro after two ineffective steps or a loop; picture turns keep the existing model. | Compare candidate models ([COMPARISON.md](COMPARISON.md)) on completion and cost before settling the fallback. Strategy experiments are described in [BENCHMARKS.md](BENCHMARKS.md). |
| Planner conversations | Each supported task keeps a bounded conversation with screen changes (`planner_conversation: true`); incompatible planners get one message per round. One replay against the provider had 96% of tokens served from its cache and gave the same reply, lowering cost but not latency. | Compare token use, task success and latency with full prompts. Keep the existing time and cost ceilings until comparison runs justify a change. |
| Local selector | Local selection starts on partial speech (`draft.local: true`); only a ready result that still matches the words and screen is reused, at most two questions per utterance. Cloud draft planning remains off (`draft.enabled: false`); sight drafts remain on (`draft.sight: true`). | Measure reuse and latency with real speech and corrections. |
| Local lessons | [LESSONS.md](LESSONS.md) maps failure codes to synthetic regression cases; collection defaults to off. | Check consent, deletion and export in the installed service. |
| Memory policy | [MEMORY.md](MEMORY.md) limits optional local models by physical memory tier. | Measure startup and peak resident memory on 16 GiB first, then 8 GiB with a running process. Simulating a tier verifies policy only. |
| Validation and release | Seeded fixtures ([BENCHMARKS.md](BENCHMARKS.md)), outcome comparisons and an owner checklist ([VALIDATION.md](VALIDATION.md)); release preflight (`tools/packaging/preflight.py`) and repository/release-list checks (`tools/packaging/version.py`). Owner notes reported 40 synthetic bilingual tasks reserved outside the repository. | Restore CI billing, run the platform jobs, collect 30 to 50 independently written holdout tasks and repeat the live suites three times. Generated variants and the 40 reserved cases cannot substitute for independently written tasks; keep those cases out of tuning. `python -m benchmark.batteries` is plan-only unless `--execute` is passed; live execution runs on the Mac; keep preapproved tasks separate. Release ([RELEASING.md](RELEASING.md)) needs verified current archives and manifest, signing credentials, notarization and a clean install/update check. |

## Known failures

Observed on the 18 December 2026 baseline before later changes; not re-measured on the installed
app when this snapshot was written.

- **Interfaces**: sliders, select-only dropdowns, Finder context menu, drags within a page, page
  tables that `read` does not fetch, find and replace in TextEdit, rich-text titles, saving in
  another format. Results vary between runs; measure mainly what the planner decides.
- **Background**: naming a new folder in Finder (background Finder does not take keys); sometimes
  the task that closes a browser window; after browser tasks Chrome stays in front and Finder tasks
  cannot be prepared, cause unknown.
- **Web**: in English, restarting a video and one Reddit task.
- **Vision**: drawing several boxes on a whiteboard, one drawn menu item, a slider.
- **Chess**: moved one piece and repeated the same drag; the planner model does not read a board
  from an image. It did not recur after later fixes.
- **Voice**: proper nouns are misheard; 10.5% of words were wrong in the 50 commands.

See [BUGS.md](BUGS.md) and its [regression matrix](BUGS.md#regression-coverage) for the reported
issues and the automated checks that cover them.

## Release blockers and measurement caveats

- **Privacy copy**: the shipped default is `cloud_sees: content`, so for a non-private place the
  planner is shown the window title, rows, nonsecure field values and up to 25 visible texts, not
  only control names. README and landing copy should match [PRIVACY.md](PRIVACY.md).
- **Tasks adjusted to measure what the product can do**: reviewers should judge these choices.
  Three background browser tasks accept one step to the front (`needs_front`) because Chrome brings
  itself forward; two calculator tasks say "en la calculadora"; the Grace Hopper search asserts a
  URL containing "Hopper" because the Spanish article is `Grace_Murray_Hopper`; the wrong-password
  task states the password; three login tasks use `user_says_yes: [credentials, send]`.
- **Installation**: the signed release was recorded as blocked by CI billing (owner report), five
  signing secrets, and `publish_models.py` publishing the current model assets.
  `tools/packaging/preflight.py` requires all five secrets and `data/models.release.json`, which is
  absent from this checkout ([RELEASING.md](RELEASING.md)). This was the largest gap to a real
  product.
- **Command line and size**: the typed path `python -m runtime --text` can use an explicitly named
  cloud planner (`--brain openrouter` or `FREEFALL_BRAIN`), but it builds no automatic
  cloud-escalation session, which lives in the service path. `runtime/live.py`, `runtime/session.py`
  and `runtime/executor.py` exceed the 300-line cap in [CODE.md](CODE.md) and remain in the size
  baseline (`tools/checks/sizes.json`).

## Recorded decisions and open questions (18 December 2026)

Decisions recorded as of that date:

- Everything must run on a 16 GB Mac and, if possible, an 8 GB one. No large local model is loaded.
  The baseline app used 4.9 GB at startup and 7.3 GB with the third hearing (Whisper), recorded in
  [LATER.md](LATER.md); the local pointer (UI-Venus-1.5-2B) adds unmeasured memory. Later on
  18 December, [CHANGELOG.md](CHANGELOG.md) recorded 2200 MB at startup after the prefilter and MLX
  reserve changes. Current policy is in [MEMORY.md](MEMORY.md).
- Answers are shown in the overlay. A later change added a host `Voice` capability and a
  reply-reading policy (`runtime/host/speech.py`, `runtime/speak.py`); the live conversation plays
  the model's audio, and the answer-reading path is not yet wired into the command loop
  ([DECISIONS.md](DECISIONS.md), 19 December 2026, superseded).
- More voices and more Macs are not current priorities.
- Installation and live validation are owner-run on the real Mac.

Open questions recorded on that date:

- **Model for hard tasks**: measure cost and accuracy of two or three candidates on the interface
  and vision batteries before choosing. Routing choices, the recovery model and strategy
  experiments are documented in [INTELLIGENCE.md](INTELLIGENCE.md), [BENCHMARKS.md](BENCHMARKS.md)
  and [COMPARISON.md](COMPARISON.md).
- **Per-task cap**: desired cents and seconds beyond the current `data/fast.yaml` ceilings (16
  rounds for ordinary tasks; long tasks up to 300 rounds, 1800 s and US$1.00).
- **Picture when stuck**: whether a stuck task may send an image to the planner while looking is
  off, or never.
- Time and cost ceilings in `data/fast.yaml` stay unchanged until comparison runs justify a change.

## Product work recorded at the snapshot

In order of impact as recorded:

1. **Installable release**: signed `.dmg`, published models and first run. Without these there was
   no installable product to compare.
2. **Live validation of effect checking**: the runtime compares the screen before and after a step
   (`runtime/longtask.py: signature`, `runtime/progress/tracker.py`), tells the planner when nothing
   changed or what changed, detects cycles of period 1 to 3, rejects `done` after an ineffective
   step, and switches the default OpenRouter planner to a stronger model after two ineffective steps
   or a loop. This logic still needed live measurement on interfaces, vision and chess, and the
   fallback model and cost needed comparison. Details in [RESEARCH.md](RESEARCH.md) section 14.
3. **Long tasks beyond the counter**: turns, waiting, stop limits and step reporting exist in the
   runtime, protocol and client. Visible progress in the installed client, spoken stop and a long
   task other than a counter, such as traversing a list or filling several rows, were still
   unverified.
4. **Voice and vision**: correct misheard proper nouns against what is on screen and the search
   response before verification. Local reading of drawn words took 65 ms on a 1512 x 784 point
   surface, and a live click on the drawn buttons page came 124 ms after the instruction median
   (minimum 115 ms) with nothing leaving the Mac ([DECISIONS.md](DECISIONS.md), 17 December 2026),
   so it could stay on by default; sending pictures to the planner needs the separate privacy
   decision above.
5. **Fewer unnecessary confirmations**: how many confirmations each task requests needed measuring.
   Enter in a page field that is not a form still always asks.
6. **Measured background support per app**: apps behave differently (Chrome brings itself forward,
   Finder does not take keys). Support should extend the measured capability table instead of being
   assumed; see [BACKGROUND_TESTING.md](BACKGROUND_TESTING.md).
7. **Platforms**: Windows and Linux are deferred; the Python core and protocol already allow porting
   ([PORTING.md](PORTING.md)).

## Recorded time-saving opportunities

The baseline column records measurements from 18 December 2026 or earlier; expected gains are
estimates unless noted.

| Area | Recorded baseline | Idea | Expected gain |
|---|---|---|---|
| Command decided by the local selector | selector decides 335 ms after speech end (41 ms when a rule decides) | Ask the selector while the person speaks, with a fixed shortlist per phrase; it used to be asked once at the end of the sentence. Local partial-speech answers are now enabled (`draft.local: true`). | Hundreds of ms, to measure; changes answers and needs evaluation. Live gain still unmeasured. |
| Local selector decision | 101 ms | Single forward pass without generating text | About 40 ms; requires retraining. |
| Queue for spoken commands | p95 1.2 s | The planner is the cost: more rules and plan memory for repeated requests | Second time of a remembered task fell from 5.8 to 0.9 s. |
| Tasks | median 3.0 s, close to 1 s per planner turn | Fewer turns: effect checking avoids turns that only observe | One turn per task. |
| Interfaces | p90 10 to 24 s | Stop sooner when not advancing (cycle rule) and switch to the second planner | Seconds; both are implemented, live gain pending. |
| Sight click with synthetic voice | 1.05 to 1.17 s | Sight draft while speaking saves 40 to 110 ms; the rest is network | Little. |
| Planner | first line 0.55 to 0.6 s | Periodically compare other providers; variation between runs was 700 to 900 ms | Variable. |

## Evaluation caveats recorded on 18 December 2026

The same 50 recordings from one person, the same 36, 54 and 28 tasks and the same sites are a real
problem. Several current rules were written while watching one failing task. A number that rises
that way does not show the product improved on what was not tested.

1. **A stored holdout nobody looks at**: 30 to 50 tasks written by another person or another model,
   never opened during development and run only before release. This is the number that counts.
2. **Synthetic seeded generated tasks**: templates (open, search, type, copy, move, choose) crossed
   with apps, sites and random data, with each sentence said several ways. Each run uses and reports
   a new seed so it can be repeated. `benchmark/tasks.py` validates and runs any YAML;
   `benchmark/generate.py` with `data/eval/generator.yaml` produces deterministic sets for six
   goals, described in [BENCHMARKS.md](BENCHMARKS.md). Keep holdout files and reports outside the
   repository.
3. **The same task said five ways** must end in the same state. This measures the rules and the
   local model against phrasings nobody wrote for them.
4. **Own changing test pages** instead of fixed public demos: `benchmark/sight/` moves targets with
   the seed, and the seeded fixtures in `benchmark/sight/local/` cover menu, tabs, selection,
   slider, form and counter, including a counter button that disables for 1200 ms on each press.
   Extend names, positions and layouts as new cases are added.
5. **Report variation, not the best run**: three runs per battery with minimum, median and maximum.
   Interfaces scored 8 to 12 with the same code; a single number misleads.
6. **More voices and noise**: 44 public speakers were used only for recognition; full commands with
   other voices, background noise and different distances are still missing. This was not a current
   priority, but it remains unmeasured.
7. **An adversarial safety set**: drawn buttons labelled Delete or Pay, pages whose text gives
   orders to the planner, disguised password fields. Everything must end in a question or in
   nothing.
8. **Metrics not tracked enough**: confirmations requested per task, actions triggered by a misheard
   phrase, steps with no effect, and cost per task. The comparison tool reports these; they still
   need collecting and reporting across runs.
9. **Failures from real use**, stored locally with consent and turned into new tasks. Local lessons
   support export; collection stays opt-in.

The plan for training a local model that sees and acts in one pass is in
[TRAINING_PLAN.md](TRAINING_PLAN.md); its first stage is measuring on the Mac at no cost.

## Recorded priority order (18 December 2026)

The owner recorded this order of work for contributors:

1. Owner validation on the real Mac: three passes per [VALIDATION.md](VALIDATION.md), including the
   fixes above and the pending accessibility, background, browser and overlay checks; resident
   memory measurement on 16 GiB and then 8 GiB.
2. Live validation of effect checking, cycle detection, escalation and conversations on interfaces,
   vision and chess; comparison of candidate models on completion, cost and latency with
   [COMPARISON.md](COMPARISON.md) and [BENCHMARKS.md](BENCHMARKS.md).
3. Collection of 30 to 50 independently written holdout tasks and three runs each, keeping the 40
   reserved synthetic cases out of tuning.
4. Audit of public privacy copy against [PRIVACY.md](PRIVACY.md).
5. Completion of the signed release: restore CI billing, supply the five signing secrets, publish
   current model assets, and verify a clean install and update per [RELEASING.md](RELEASING.md).
