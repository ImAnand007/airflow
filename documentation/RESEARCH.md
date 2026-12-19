# Research

Research notes behind Freefall's design. Measurements were taken on an Apple M3 Pro with 36 GB
and macOS 26.3.1 unless stated. Dates mark when a finding was recorded; external claims that were
not reproduced here are marked as such. Current decisions are in [DECISIONS.md](DECISIONS.md),
benchmarks in [BENCHMARKS.md](BENCHMARKS.md) and [PERFORMANCE_RESEARCH.md](PERFORMANCE_RESEARCH.md),
and third-party notices in [THIRD_PARTY.md](THIRD_PARTY.md).

Key findings:

- **Speech.** Parakeet TDT 0.6B v3 (CC BY 4.0) re-decoded through MLX every 160 ms gives the best
  Spanish and English transcripts on one model. Small per-language streaming models are faster but
  mishear Rioplatense voseo.
- **Action selection.** Rules resolve most commands without a model. A fine-tuned local selector
  chooses among a shortlist; prompt order and caching decide whether a model step takes about
  0.55 s or about 2 s. The cloud planner is the last stage.
- **Screen vision.** Reading a window's pixels is cheap and local; locating a named control in an
  image is expensive enough that the cloud planner is used for whole-window pointing, with a small
  local pointer for unnamed icons.
- **Open work.** Remaining items are marked explicitly; most are in sections 13 and 14.

## 1. Vendored accessibility reader

The accessibility reading layer is vendored unchanged in `vendor/` under MIT; see
[THIRD_PARTY.md](THIRD_PARTY.md) for attribution and licenses. It reads the accessibility tree with
batched attribute reads, enforces time and node budgets, and walks breadth-first so a tight budget
drops depth rather than whole branches. The executor, safety gate, audio loop and action-line
format are maintained in this repository.

## 2. Streaming speech recipe

The vendored streaming engine is MIT (see [THIRD_PARTY.md](THIRD_PARTY.md)). Its recipe:

- **Cut audio.** Each example is an utterance cut at a random 80 ms step; 15% of cuts are at the
  very end (`--end-p 0.15`).
- **Targets.** Every word that is due, end-of-text, then the next 2 words as a guess (`--ghost 2`,
  loss weight 0.3).
- **When a word is due.** The code uses
  `emit = max(start + min(0.5 * duration, 0.10), end - lead)` with `--lead 0.12` by default: 120 ms
  before the word ends, and never before half of it (at most 100 ms) was heard. The flags of the
  released model are not in the README, so the lead of the published weights is unconfirmed.
- **Selective distillation.** `--kd-agree` with `--kd 0.5`: the teacher is used only where its best
  token equals the target.
- **Padding frames and quantization.** `--pad`; `--qat 4` with the front end excluded
  (`--qat-keep encoder\.embedder`). Vocabulary pruned from 32,768 to 19,007 tokens.
- **Run.** Batch 48, learning rate 3e-5, 60,000 steps, on one AWS `g6.xlarge` or `g5.xlarge`
  (L4 or A10G GPU).
- **Data.** LibriSpeech 960 h, People's Speech about 300 h, 25 h of synthetic Kokoro speech. Real
  speech is transcribed by a teacher (Moonshine Medium) and kept only when the teacher's words
  equal the reference; word times come from forced alignment.

Published results for the untrained Moonshine Tiny run through the same engine
(`tiny-nohold-pad`) on LibriSpeech test-clean:

| Configuration | WER | Median word latency | Revisions per word |
|---|---:|---:|---:|
| Moonshine Tiny, official runtime | 4.4% | +270 ms | 2.09 |
| Moonshine Tiny, no hold-back + padding frames (no training) | 3.3% | **-90 ms** | 2.72 |
| Trained `Earlybird-29M` | 2.8% | **-90 ms** | 1.73 |

Earliness is a property of the decoding engine, not training: the released Moonshine Tiny already
runs 90 ms ahead of the speaker without hold-back and with padding frames. Training buys fewer
revisions, usable confidence and next-word guesses, and Rioplatense accuracy. Published noisy
speech results report 32.0% WER for the trained model against 8.9% for Whisper base with babble
noise at 10 dB.

## 3. Speech models measured on this Mac

Licenses, from Hugging Face model metadata on 2026-12-16:

- `nvidia/parakeet-tdt-0.6b-v3`: **CC BY 4.0**. The MLX, Core ML and GGUF builds carry the same tag.
- `moonshine-ai/moonshine-streaming-tiny-es` (108 MB) and `-small-es` (452 MB): **MIT**. Streaming
  checkpoints also exist for de, ja, ar, vi, zh and tl.
- Older non-streaming `moonshine-ai/moonshine-tiny-<lang>` models are `license: other`; not used.
- `sahilmahendrakar/Earlybird-29M`: MIT.

Five commands spoken by system voices (three Spanish, two English), 80 ms chunks:

| Model | Size | Compute | Spanish with voseo | English |
|---|---:|---:|---|---|
| Parakeet v3, MLX, re-decode every 160 ms | 0.6B | 84-88 ms per update (GPU) | "Abrime Spotify y poné algo de spineta." | "Open Spotify and play kind of blue." |
| `moonshine-streaming-tiny-es`, streaming engine | 108 MB | 9-11 ms per step (1 CPU thread) | "abrí mi spotify y poné algo de espineta" | not applicable |
| `moonshine-streaming-small-es`, same engine | 452 MB | 28-41 ms per step | "abrí mi spotify y poné algo de espineta" | not applicable |
| `Earlybird-29M` | 16.8 MB | 10-12 ms per step (1 CPU thread) | not applicable | "Open Spotify and play kind of blow" |

- Parakeet decodes a 0.5 s prefix in 70 ms and a 2.5 s prefix in 93 ms. It has "Abrime Spotify."
  after 1.0 s of audio, before the word "Spotify" has ended by its own token times.
- `parakeet-mlx`'s own streaming mode is not usable at 80 ms chunks: about 190 ms per step, wrong
  text, and a crash on two of five files. Re-decoding is the way.
- The small Spanish model hears voseo as other words ("abrime" as "abrí mi", "cambiá" as
  "cambié"). That is the gap Spanish training has to close.
- Language detection: the two small models can run side by side and the more confident one wins
  (`Earlybird-29M` word confidence on Spanish audio was 0.03-0.43). Parakeet gives no language
  code, so the multilingual path detects it from the transcript with each language pack's
  frequent words.

These are five synthetic utterances used to pick a starting model, not a benchmark. Later
measurements of 8-bit Parakeet, non-Latin token masking and the second hearing are in
[PERFORMANCE_RESEARCH.md](PERFORMANCE_RESEARCH.md) and [DECISIONS.md](DECISIONS.md).

## 4. Local brain and candidate models

A local planner (`Qwen/Qwen3.5-2B` on llama.cpp, Q4_K_M) took 545-595 ms per decision with the
2.7k-token element list cached and 8-17 output tokens; about 2.0-2.4 s when the list was new. It
understands Spanish commands for single steps. Prompt order matters: with the element list first
and the command last, the local server reuses its cache for the list and a decision drops from
about 2.0 s to about 0.55 s. While the user is still speaking, only the last few tokens change.

| Model | License | What it is | Status |
|---|---|---|---|
| `Qwen/Qwen3.5-2B` | Apache 2.0 | Plain 2B chat model | Measured above; available as a local planner (`tools/scripts/local_brain.sh`) |
| `LiquidAI/d1-2B` | **LFM Open License v1.0**: commercial use only under US$10M revenue | One-pass decision model | **Excluded** by the permissive-license policy |
| `inclusionAI/UI-Venus-1.5-2B` | Apache 2.0 | Screenshot grounding | Adopted as the default local pointer for icon locating; see section 10 and [DECISIONS.md](DECISIONS.md) |
| `Hcompany/Holo-3.1-0.8B` | Apache 2.0 | Screenshot grounding | Selectable with `pointer_model`; 96/179 correct at 1024 px, median 936 ms |

The action selector that ships is a fine-tuned Qwen3-0.6B with a prefilter; its measurements are
in section 9.

## 5. LoRA tooling on Apple Silicon

Selector training moved to rented GPUs: one pass over the data took about 10 hours on this Mac
against about 40 minutes for two passes on an RTX 4090. Qwen3.5's linear-attention layers had no
fast training path in MLX and ran out of memory on a 24 GB GPU, so the selector uses a standard
transformer, Qwen3, instead. Whether `mlx-lm` can train a LoRA on a 2B Qwen3.5 in a few hours on
this Mac remains unmeasured.

## 6. Landscape survey

A survey of public computer-use projects on 2026-12-16 found no project offering local voice
computer use in Spanish; the locally trained projects listed were English-only.

## Cost estimate

Planning estimate from 2026-12-16, not a quote. Actual spending is logged in [COSTS.md](COSTS.md).

| Item | Basis | Estimate |
|---|---|---:|
| Training data, 20,000 commands | DeepSeek V4.1 Flash 1214 batch, US$0.05 per M input and US$0.20 per M output; about 3k input tokens each | US$3-5 |
| Spanish early-word STT | 60,000 steps at batch 48 plus data preparation, one 24 GB GPU for 15-30 hours | US$8-18 |
| Selector LoRA, 0.6B-2B | 1-3 GPU hours, or overnight on this Mac if MLX training fits | US$0-3 |
| Planner while developing | US$0.15 per M input | under US$2 |

## 7. OpenAI Skydive: public lessons

Read in public analyses of OpenAI Skydive; not confirmed by OpenAI and not run here.

- **Accessibility channel.** Skydive keeps an accessibility-tree channel next to its video: it
  enables accessibility in Electron and Chromium apps, compresses the tree (flattens containers,
  prunes what is not visible, ties titles to controls) and sends the model only the difference from
  the previous tree. Physical mouse or keyboard input makes it release held keys, drop queued
  actions and look again. It asks the system whether secure input (a password field) is active
  before typing, turns off "double space makes a period" while it types, drops actions computed
  for a stale screen, and times every step in 12 stages.
- **Latency.** A step has five stages: capture, reading the context, decoding, dispatch and waiting
  for the app. Decoding is the small one, so the reported 17x to 26x cannot come from a faster
  model: it comes from removing the screenshot round trip. The 26x figure is a reaction time
  (screen changed to click); on whole tasks the reported gain is about 5.5x because the app's own
  response time is inside the measurement.
- **Adopted here.** The accessibility-first base; tree diffs in incremental planner conversations
  (`runtime/treediff.py`, `runtime/conversation.py`); stopping when the user touches the mouse or
  keyboard (`runtime/takeover.py`); the system secure-input check (`runtime/secure.py`); and both
  numbers in reporting: time to the first action and time until the command is done.
- **Perceived frame rate.** One public analysis states that Skydive streams 30 frames per second
  but perceives about 3 to 5 distinct frames per second. The figures were in an image and were not
  verified; no change was made from them.

## 8. What the first human recordings showed (2026-12-16)

51 Spanish commands recorded by one Rioplatense speaker (`python -m benchmark.record`), run through
the speech model without executing anything:

| | Synthetic voice | Human voice | Human voice after the fixes below |
|---|---:|---:|---:|
| Word error rate | 6.2% | 13.4% | 13.4% |
| Language detected as Spanish | 100% | 82% | 94% |
| The rules reach the same decision as with the exact text | not measured | 84% | 88% |

- Parakeet writes voseo imperatives as infinitives ("mostrá" becomes "mostrar"). Infinitives were
  added to the pack's verbs; they are valid commands anyway.
- Short commands with an English brand name make Parakeet switch language on its own ("abrime
  YouTube" came back as English words, "andá a GitHub" in Cyrillic). Language detection now falls
  back to the system language and to whichever pack knows the verb.
- Six commands still fail, all because of what the speech model heard. With a real voice the
  bottleneck is speech recognition, not the rules.

One speaker is not a benchmark; these numbers describe that voice. Later speech measurements on
the recordings are in [PERFORMANCE_RESEARCH.md](PERFORMANCE_RESEARCH.md).

## 9. Trained action selector (2026-12-16)

The first trained adapter used Qwen3-1.7B with a LoRA (rank 16, attention and MLP projections),
trained for two passes over 19,092 Spanish and English examples on one RTX 4090 (40 minutes,
US$0.84 including a failed first attempt), merged and converted to MLX. Evaluated on this Mac on
600 commands per language from screens and apps not in training
(`python -m training.eval_selector --limit 600`), with the fine-tuned prefilter choosing
candidates:

| First Qwen3-1.7B adapter | Spanish | English |
|---|---:|---:|
| Untrained Qwen3-1.7B, full commands | 0% | 0% |
| Trained, 8 bits, 8 candidates: all | **84.5%** | **82.8%** |
| ... full commands | 83.2% | 81.4% |
| ... commands cut short (the right answer is `wait`) | 90.3% | 90.0% |
| The prefilter's 8 candidates contain the answer | 99.2% | 97.6% |
| Decision time, median / p90 | 275 / 316 ms | 263 / 312 ms |
| Tokens processed per decision (without the warm cache) | 167 (301) | 162 (296) |
| Same, 4 bits: all / decision median | 80.2% / 232 ms | 81.5% / 218 ms |

On the rented GPU, before quantization and on the public held-out set, the same adapter scored
83.3% (es) and 83.0% (en).

The shipped selector later moved to **Qwen3-0.6B** (Apache 2.0) with the LoRA. On the same
600 held-out commands per language it scored 91.2% Spanish and 88.5% English at about 120 ms per
decision, against 90.5% and 90.3% for the 1.7B at 285 ms: the accuracy difference was within noise,
the latency difference was not. The shipped model was trained on every screen, including the
held-out ones; the quoted 0.6B numbers come from the sibling model that did not see them. See
[DECISIONS.md](DECISIONS.md) for the full decision and prompt-regression history.

Observed failure modes at the time: screens whose labels are numbers (on the calculator, "poné un
siete" pressed element #7 instead of the button labelled 7), and commands that chain several
presses.

## 10. Seeing the screen: what was read and measured (2026-12-17)

Read on the public web, not run here unless noted.

**A phone mirrored on the Mac (Apple's iPhone Mirroring, bundle `com.apple.ScreenContinuity`).**

- Its window has no accessibility elements inside the phone's picture (open-source drivers report
  zero children), so it can only be worked on by sight. Its "iPhone in use", paused and locked
  screens are ordinary Mac views with names.
- It takes clicks and keys that another program posts only at the hardware's level and with the app
  in front; events sent to its process are dropped. It forwards raw key codes to the phone and
  ignores the characters a key event carries, and it drops a modifier given as a flag. A scroll
  needs the phases a trackpad sends. These are reports from open-source drivers, not reproduced
  here.
- Its window can be captured by another program; only some video inside it comes out black.
- The phone has to be locked and near, one Mac and one phone at a time; the feature is not
  available in the European Union.
- What this repository has for it, not yet run with a phone: `data/fast.yaml: input.hardware_apps`
  (events at the hardware's level, text typed as keys of a US keyboard, modifiers as keys of their
  own). A scroll with trackpad phases is not done.

**Local models that point at controls.**

- Several 2 to 4 billion parameter screenshot-grounding models have MLX builds of 1.8 to 5 GB
  under Apache 2.0 or MIT. Their makers report 89 to 95% on ScreenSpot-v2 (external vendor
  claims).
- Nobody reports one under 300 ms per picture on a Mac. The fastest figure found is 692 ms on an
  M5 Max for a 5 GB model; others report 1.7 to 7 s on smaller machines.
- Measured here the same day: the planner's own cloud model answers a pointing request whole in
  about 0.5 s and was right 10 times in 10; reading the words drawn on a surface on the Mac takes
  65 ms and needs no model (see [DECISIONS.md](DECISIONS.md)). A general local screenshot model
  would be slower than both and add gigabytes, so it is not used in place of the cloud planner.
  A narrower local pointer for unnamed icons is installed: `UI-Venus-1.5-2B` is right on 101 of
  179 named controls at 768 px (995 ms) and 135 of 179 at 1024 px (1509 ms), against 96 of 179 in
  936 ms for `Holo-3.1-0.8B`; the default stays at 1024 px because a wrong click costs more than
  half a second.
- Apple's built-in frameworks return text, tables, barcodes and salient rectangles from a picture,
  and a point mask on newer macOS versions; none finds a control named in words.

## 11. Where the local selector's time goes (measured 2026-12-17)

`benchmark/selector_time.py`, on an Apple M3 Pro with 36 GB, MLX 0.32.5: 60 held-out commands
(30 per language, seed 17), shortlist of 8, the labels of each screen embedded beforehand as
happens at the start of speech, 5 warm-up decisions.

| Stage | Median / p90 |
|---|---|
| shortlist | 4.5 / 5.5 ms |
| first pass over the prompt (166 tokens) | 56.7 / 65.7 ms |
| each further token (6 of them) | 6.5 / 7.0 ms |
| whole decision | 100.7 / 117.7 ms |

- The first pass is 56% of a decision and decoding the answer 39%.
- Keeping the model's state for the screen part of the prompt would save nothing today: the
  shortlist is chosen from the words, so that part is the same as the one before only 12.5% of the
  times the words grow.
- Stopping once the answer is determined and a pipelined decode loop each save 5 to 6.5%, under
  the 10% that would justify the change. Nothing in `action/` was changed.
- A design that decides in one forward pass with no token generated would save the decode share
  (about 101 to about 62 ms) with 8 candidates and nothing with 16, covers about 96% of the
  expected replies (the rest type text or press several things), and needs a new answer format and
  a new training run. Scoring the candidates without retraining agreed with the greedy answer on
  57 of 57 replies it can express and was slower (105 against 97 ms).
- The shortlist holds the right element in 99.0% (es, 3,571 commands) and 97.8% (en, 3,238) of the
  held-out commands at 8 (`benchmark/shortlist_recall.py`); 99.6% and 98.9% at 16.
- The shipped selector was trained on these screens too: the times stand, an accuracy read from
  these cases would be optimistic.

## 12. A prototype of the single-model design (read 2026-12-18)

Read in a public announcement, not run: a research prototype announced on 18 Dec 2026.

- One 4B model that takes speech, screen updates and the receipts of its own actions into one
  shared key-value cache, so it listens, watches and acts at once.
- A control head can hold or cancel an action already under way; output heads give the action, the
  coordinates, the keys and the scroll amount in one forward pass, with no text generated.
- Its author reports 124 dots clicked in 14 s, 86.6 ms median per click, on a demo of clicking
  dots, and says it does not generalize to other tasks (a weak base model, little training data).
  Weights, code and data are announced, not yet published; the license is not stated.
- For comparison, measured here under other conditions: 41 ms median to a first action a rule
  decides, 101 ms for a decision of the local model, 122 to 214 ms for a click on a drawn word read
  on the Mac, 0.7 to 1.2 s for a click that needs a picture sent to the planner. The last one is
  where a model of this kind could be far ahead.
- **Future work when it is published:** read the license, its size and languages, and measure it as
  a local eye for point actions (a click, a drag, a slider on something drawn), which is what the
  cloud planner does slowly and badly today. Its own limits (it hears speech itself, probably
  English only; it does not generalize) make it a candidate for one stage of the cascade, not a
  replacement for it.

## 13. Per-app allowlist (open idea, future work)

macOS Accessibility permission is all-or-nothing, so an app-level allowlist decided by rules
before any action would add useful control alongside the rest of the safety gate. This repository
already has work in a window behind the user's app (11 of 13 tasks on 18 Dec with Finder tasks
first, 9 of 13 in their original order; [CHANGELOG.md](CHANGELOG.md)), stopping on user takeover,
and places that are never shown to a planner. It does not have an allowlist of apps the person
permits it to act in, a cursor drawn where it acts behind, or more than one request at a time. The
allowlist is cheap to add and is not built yet.

## 14. Follow-ups and open items

1. **Progress feedback, cycle detection and completion checks (implemented).**
   - `runtime/progress/tracker.py` reports an unchanged screen to the planner, counts ineffective
     steps and detects cycles of period 1 to 3: the first repeat warns, a repeated cycle halts the
     task.
   - `runtime/longtask.py: is_looping` stops a planner from repeating the same line for a fourth
     time on an unchanged screen.
   - `runtime/session.py` verifies the last action locally before accepting a `done` in the same
     reply, and asks for a corrective turn when the effect is unverified.
   - `runtime/conversation.py` with `runtime/treediff.py` sends only screen changes in incremental
     planner conversations (`planner_conversation: true` in `data/fast.yaml`).
   - `runtime/escalation.py` switches the default OpenRouter planner once to
     `deepseek/deepseek-v4-pro` after two ineffective steps or a loop.
2. **Keyboard layout-aware shortcuts (implemented; one related item open).**
   - `runtime/layout.py` reads the active layout with `UCKeyTranslate` through Carbon, keeps a US
     table as fallback, and `runtime/keys.py` resolves single-character shortcuts through it.
     Named keys keep fixed codes; text still goes as Unicode strings unless a caller uses
     single-character chunks. Tests are in `tests/test_layoutkeys.py`.
   - **Open:** pages that read physical key codes may need one real key press per character; see
     [BUGS.md](BUGS.md).
3. **Aim by description for drawn targets (future work).**
   - Proposed: a plan line that aims with words on a surface, for instance
     `drag #N "the white pawn on e2" "the e4 square"`. One request resolves it with the picture
     and descriptions and answers points or nothing. Nothing means the line fails and the plan
     stops there.
   - A point goes through `runtime/pointrules.py` exactly as the planner's own points do. Two
     options: the local pointer (`runtime/vision.py: locate`, nothing leaves, about 1.5 s) or a
     more accurate cloud model given the same picture.
   - Measured on 17 Dec ([DECISIONS.md](DECISIONS.md)): the planner's own points were 5 to 45
     points off with faint lines; one cloud model was 0 to 4 points off in 631 to 762 ms on a
     two-line pointing request; another placed 10 of 10 within 40 points in 1133 ms. The chess
     task moved one piece and then repeated the same drag; several boxes on a whiteboard, an item
     of a drawn menu and a slider fail in the sight battery.
   - Would be measured on failing sight-battery tasks and the chess task: distance from target,
     time and cost per aimed line against the planner's own points. Limits: one more request per
     aimed line, so only for drags and small targets; a second cloud model sees a picture, so the
     same privacy rules apply (off as shipped, never for a private place), and choosing it is the
     user's decision.
4. **Background editing through accessibility (partly implemented; general path open).**
   - Implemented in `runtime/backgroundedit.py` and `runtime/executor.py` for Finder inline name
     fields: writes once through `AXValue` or `AXSelectedText`, reads the value back and verifies
     the whole name, cancels if unverified, and uses `AXConfirm` or `AXCancel` when advertised.
     It never retries as key events.
   - **Open:** general background `type`, `return` and `escape` through accessibility for any
     focused element, and a measured table of what each app allows ([NEXT.md](NEXT.md)). A mouse
     event carrying a window number is not adopted: clicking by coordinates in a window that is
     not in front is what the project refuses today.
5. **Two voice-loop improvements (future work).**
   - **Row of presses:** `key COMBO xN` in `runtime/actions.py` with a cap, every press judged by
     the gate and checked against the stop flag. Today `key` presses one combo per line;
     `runtime/repetition.py` repeats one harmless line every 0.6 s until told to stop (5 scrolls in
     5.1 s). A planner that needs twelve presses writes twelve lines or goes round by round, where
     it is weakest.
   - **Sound pauses; only words stop:** during a long phase, hold the next line (never the one
     under way) when a sound starts until its words are known; a stop phrase stops, anything else
     lets go. Today `runtime/hush.py: StopListener` decodes only for stop phrases during long
     phases, so between the first sound of "pará" and its decode the command keeps acting. The
     stop phrases and fillers already exist in `data/lang/<code>.yaml`.
   - Would be measured on step-by-step tasks (slider with arrow keys, date picker, long list) in
     time and planner rounds, and with a recorded stop phrase during the counter task, counting
     actions after the first sound and pauses that should not have happened.
6. **Pointer accuracy and a native-resolution second pass (future work).**
   - `runtime/vision.py: locate` scales the window picture so its longer side is
     `pointer_side: 1024` and asks UI-Venus-1.5-2B once: 135 of 179 named controls in 1509 ms;
     101 of 179 at 768 (995 ms). A window as wide as a 1512 point Retina screen is 3024 pixels, so
     at 1024 an icon of 16 points is about 11 pixels.
   - Proposed: in `benchmark/`, not in the product, a first pass at 768 and then one pass on a
     native crop of 512 to 768 pixels around the point, on the same 179 controls. About two
     requests of a second each against one of a second and a half, so it is taken only if clearly
     more often right.
   - Also proposed: run the pointer on ScreenSpot-Pro (its macOS part) and OSWorld-G with a
     harness kept in this repository; getting the sets is a download and needs approval. Limits:
     a wrong click costs more than half a second, and a second pass has to beat that trade-off.

### Already here

A request to be shown something ("where is the export button") is drawn on the screen instead of
pressed: `runtime/live.py: _pointed_clause`, `runtime/marks.py: PointingBrain`, the packs'
`point_words` and the `draw`, `note` and `erase` lines.

### Not taken

- A model that scores the risk of an action; the gate stays rules.
- A picture of the screen at every step.
- A private accessibility call that reads the tree in one go; the vendor code is not edited and
  their own notes say a wrong option type crashes the app being read.
- Speech sent to a cloud model, or to the system's recognizer when it falls back to a server.
