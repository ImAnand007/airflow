# Later

Ideas and work in Freefall that are intentionally deferred past the first Mac release.

## Deferred ideas

- Windows (UI Automation) and Linux (AT-SPI2) executors; see [PORTING.md](PORTING.md).
- Spoken confirmation while a confirmation prompt is on screen.
- Warm the local selector's state when the front app changes as well as when speech starts, to avoid
  cold-cache decisions.
- Evaluate Valen-Decision-1.5-2B as a one-pass candidate picker: build its patched llama.cpp
  runtime on macOS and measure it.
- Evaluate Sico-GUI-4B on this Mac as a selector candidate.
- Run the two small speech models side by side as a language detector for the per-language path
  (implemented as `PickByConfidence`; not evaluated).
- Constrained decoding in the selector so it can only emit element ids present in the shortlist.
  A reply with an unknown id or verb becomes `wait` today, but the model can still generate it first.
- Parakeet on the Neural Engine through Core ML so speech and the selector do not share the GPU.
- A single end-to-end streaming model (audio and screen in, actions out). It is a different
  architecture from the current cascade; revisit only if such a model is released with weights and
  a permissive license.
- An external computer-use harness for open-ended tasks. Open-ended activities now route as long
  tasks to the cloud planner (`runtime/routing.py: activity_like`); the external harness stays
  deferred.

## Next

1. **Speech**: a language-forced second pass on short uncertain clips, for example Whisper
   large-v3-turbo, measured against the current baseline; collect a separate, consented
   Rioplatense and English corpus before any fine-tune. The 51 existing clips (one speaker: 13.4%
   WER and 88% rule agreement after language fixes, not a population estimate) remain
   evaluation-only.
2. **A signed app** with permission onboarding, per-app consent and tap-health checks.
3. **A one-pass scorer instead of the generating selector.** The selector (Qwen3-0.6B + LoRA)
   writes its answer token by token: 118 ms per decision, 91.0% Spanish / 88.3% English on
   held-out apps. A scorer that reads the shortlist once and ranks candidate/action pairs (plus
   wait, clarify, absent and done) could decide in one forward pass, the audit's route to about
   100 ms per decision ([AUDIT.md](AUDIT.md)). It needs a training run with the prefilter's real
   distractors, repeated labels, numeric labels, targets outside the shortlist and cases where
   doing nothing is right, split by app and by speaker, and has to beat the current numbers on the
   same held-out set before it replaces anything. The selector's prompt is pinned by
   `tests/inference/test_selector_prompt.py`; a new model brings its own prompt and its own pin.

## Release 2: delegated multi-step tasks

The first release drove the screen one spoken step at a time. The second release handles delegated
multi-step tasks with an optional cloud planner such as DeepSeek V4.1 Flash, while execution stays
local. It is now in the tree: a task loop that plans, acts, observes and replans when a line cannot
run on the screen it was planned for (`runtime/session.py`, `runtime/longtask.py`); one stateless
message per round, with an optional per-task conversation that sends only what changed shipped off
(`runtime/conversation.py`, `runtime/treediff.py`; `planner_conversation: false`); task-scoped page
read memory that clears at privacy boundaries (`runtime/notebook/`); relevance-selected screen
context on large screens (`runtime/relevance/`), bounded receipt progress and closing hints
(`runtime/planhints.py`, `runtime/taskprogress.py`), repeat and loop guards
(`runtime/loops.py`, `runtime/progress/`), stop-aware background delivery with bounded 60-second
exclusions (`runtime/background/`, `runtime/capabilities.py`), and screen answers that fail closed
on terminal, private and sensitive screens (`runtime/contextanswer.py`); reading content (the text
of a page) and answering as text on screen; long tasks with turn, time and cost ceilings; and the
judge that checks completion and early completion.
Open-ended activities route as long tasks (`runtime/routing.py: activity_like`).
The goals to validate are unchanged: answer a question about what is on screen; change things that
need several steps; read a page and write from it; carry a task across apps; multi-step shopping;
edits in creative tools. Out of scope: sound triggers such as a finger snap. Writing code: the
agent should know how to hand the work to specialised development tools and use them as a last
resort rather than write code itself. It still needs a live run on the Mac before its numbers are
published.

Where the speed comes from, as engineering goals tied to validation (see
[RESEARCH.md](RESEARCH.md) section 7):

- **The cloud plans, this Mac acts.** The planner streams a short list of intents ("open the mail
  from Lia", "press the link") and the local selector grounds and executes each as its line
  arrives (about 120 ms per decision), while the planner is still writing the next one. One round
  trip per task, not per click. Validate with time to first action and planner round count.
- **No screenshot round trip** for what the accessibility tree already says; pixels only for what
  it does not. Validate the latency saved on each platform.
- **Send one small message per round**: a task ships one stateless message per round
  (`planner_conversation: false`), with relevance-selected screen context (`runtime/relevance/`),
  task-scoped page read memory (`runtime/notebook/`) and one bounded receipt progress line
  (`runtime/taskprogress.py`), so the prompt does not grow without bound; a per-task planner
  conversation that sends only the changes is available and off (`runtime/conversation.py`,
  `runtime/treediff.py`). Confirm the token use of both.
- **A warm, cached prefix**: instructions and screen first, the command last, so only a few tokens
  are new per call; this is already the planner prompt order. Provider route choice matters: an
  early measurement was 442 ms against 1013 ms, and later routing tests measured a 548 ms median
  to the first line for the fastest route against 557 ms for the default.
- **Rules and the local model first, as now**: most steps of a task never need the cloud.
- **Publish both numbers** for every task: time to the first action and time until the task is
  done.

Still to build: additional typed gestures for creative tools, and a hand-off to development tools
for code and to an external computer-use harness for open-ended tasks.

Open decisions: whether answering questions about mail or calendar content may send that content to
the cloud planner (banks, government sites, mail and messages stay local regardless of settings);
which workflows define done; how much a task may spend.

## Product direction

The goal is to drive the Mac by voice: open a program or a page and use it, in one window, with the
pointer visibly going to what is touched. Not a set of disconnected shortcuts.

- **Preference memory.** "Open the calendar" should open Google Calendar for someone who uses
  that instead of the Mac's Calendar. Aliases can already be taught by voice and kept on the Mac;
  automatically learning which app or site a person means from what they actually use is future
  work and stays on the Mac.
- **Any app, not only the ones in the examples:** editors, Blender, web apps.

## Open issues (17 Dec 2026)

- **Navigating in process.** Going to a page costs 120-180 ms of `osascript` start-up; the same
  script through NSAppleScript took 45 ms in a test. NSAppleScript requires the main thread and
  actions run on a worker, so it is worth adopting only with a safe way to hand work to the main
  thread.
- **Tasks that leave nothing on the Mac.** The local selector decides one step; it does not plan.
  A local planner is a model choice and a training run.
- **Pointer gesture.** The pointer glides visibly before a press, typing, drag or menu command
  (`data/fast.yaml: pointer.ms`, 180 ms by default). It is intentional so the user sees what is
  about to be touched; a shorter glide is a setting.
- **Memory.** 4.9 GB at start on the M3 Pro, 7.3 GB with the third hearing; the 16 GB and 8 GB
  tiers still need measurement. See [MEMORY.md](MEMORY.md).
- **Mercado Libre benchmark task.** Mercado Libre sends some automated visits to an
  account-verification page, and the sort-by-price rule then lands on the home page. There is
  nothing to fix in the rule; the benchmark task is flaky.
