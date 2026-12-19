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
- Rank or prune menu items in the element list per command; terminal apps can add roughly 300 lines.
- Constrained decoding in the selector so it can only emit element ids present in the shortlist.
  A reply with an unknown id or verb becomes `wait` today, but the model can still generate it first.
- Parakeet on the Neural Engine through Core ML so speech and the selector do not share the GPU.
- A single end-to-end streaming model (audio and screen in, actions out). It is a different
  architecture from the current cascade; revisit only if such a model is released with weights and
  a permissive license.
- Open-ended tasks through an external computer-use harness.

## Next

1. **Speech**: a language-forced second pass on short uncertain clips, for example Whisper
   large-v3-turbo, measured against the current baseline; collect a separate, consented
   Rioplatense and English corpus before any fine-tune. The 51 existing clips (one speaker: 13.4%
   WER and 88% rule agreement after language fixes, not a population estimate) remain
   evaluation-only.
2. **Local visual fallback** for canvases and drawn controls the accessibility tree does not
   describe, with explicit abstention when the content cannot be read.
3. **A signed app** with permission onboarding, per-app consent and tap-health checks.
4. **A one-pass scorer instead of the generating selector.** The selector (Qwen3-0.6B + LoRA)
   writes its answer token by token: 118 ms per decision, 91.0% Spanish / 88.3% English on
   held-out apps. A scorer that reads the shortlist once and ranks candidate/action pairs (plus
   wait, clarify, absent and done) could decide in one forward pass, the audit's route to about
   100 ms per decision ([AUDIT.md](AUDIT.md)). It needs a training run with the prefilter's real
   distractors, repeated labels, numeric labels, targets outside the shortlist and cases where
   doing nothing is right, split by app and by speaker, and has to beat the current numbers on the
   same held-out set before it replaces anything. The selector's prompt is pinned by
   `tests/test_selector_prompt.py`; a new model brings its own prompt and its own pin.

## Release 2: delegated tasks, faster than OpenAI Skydive

The first release drives the screen: open, touch, type, scroll, one spoken step at a time. The
second release should do what the OpenAI Skydive demo shows, with DeepSeek V4.1 Flash in the
cloud as the brain, and do it faster. From that demo, in scope: answer a question about what is
on screen ("what's going on during that review?", "what should I prioritize?"); change things
that need several steps ("move the crit to tomorrow"); read a page and write from it (a recipe
into a list of ingredients); carry a task across apps (a screenshot or a short screen recording
attached to an email, with the message written for the user); multi-step shopping; edits in
creative tools. Out of scope: sound triggers such as a finger snap. Writing code: the agent
should know how to hand the work to specialised development tools and use them as a last resort
rather than write code itself.

Where the speed has to come from, based on the sources reviewed in [RESEARCH.md](RESEARCH.md)
section 7:

- **The cloud plans, this Mac acts.** OpenAI Skydive pays a model round trip per step. Here the
  planner should stream a short list of intents ("open the mail from Lia", "press the link") and
  the local selector should ground and execute each as its line arrives (about 120 ms per
  decision), while the planner is still writing the next one. One round trip per task, not per
  click.
- **No screenshot round trip** for what the accessibility tree already says; pixels only for what
  it does not. A third-party teardown estimates 17x to 26x from removing that round trip rather
  than from a faster model; its numbers are illustrative, and the reported whole-task gain is
  about 5.5x because the app's own response time is included.
- **Send the difference, not the screen**: after each step, only what changed in the tree, as
  public analyses of OpenAI Skydive describe for its accessibility channel. The runtime already
  has per-task planner conversations using `runtime/treediff.py`; confirm the token savings for
  every supported planner.
- **A warm, cached prefix**: instructions and screen first, the command last, so only a few tokens
  are new per call; this is already the planner prompt order. Provider route choice matters: an
  early measurement was 442 ms against 1013 ms, and later routing tests measured a 548 ms median
  to the first line for the fastest route against 557 ms for the default.
- **Rules and the local model first, as now**: most steps of a task never need the cloud.
- **Publish both numbers** for every task: time to the first action and time until the task is
  done.

What has to be built: a task loop on top of the current one (plan, act, observe, replan only when
the screen is not what the plan expected); reading content (the text of a mail, a page, a
calendar event) and answering as text on screen (the overlay already displays written answers);
tools the planner can call besides the screen (screenshot and screen recording to a file,
composing a message, the clipboard, files); additional typed gestures for creative tools; and a
hand-off to development tools for code and to an external computer-use harness for open-ended
tasks.

Open decisions before starting: whether answering questions about mail or calendar content may
send that content to the cloud planner (the first release keeps banks, government sites, mail
and messages local regardless of settings); which workflows define done; how much a task may
spend.

## Product direction

The goal is to drive the Mac by voice the way OpenAI Skydive does: open a program or a page and
use it, in one window, with the pointer visibly going to what is touched. Not a set of
disconnected shortcuts.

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
