# Training plan: a model that sees, listens and acts

Research plan as of 18 December 2026. The model catalog was read from Hugging Face on that date.
No training for this plan has been run yet; the pre-training measurements below were run on this
Mac. Estimates are labeled as such.

## 1. Goal

A single small model that receives words as they are spoken, the screen, and the result of its own
actions, and in one pass, without generating text, outputs: not yet, cancel, or an action with its
coordinates, key, or scroll amount. This is the design described by the third-party prototype in
section 12 of [RESEARCH.md](RESEARCH.md). In Freefall it would enter first as one stage of the
cascade (the "local eye" for clicks, drags and sliders on drawn elements), not as a replacement for
rules.

## 2. Base models

| Model | Parameters | License | What it is | Fit for Freefall |
|---|---:|---|---|---|
| `Qwen/Qwen3.5-2B` | 2.27 B | Apache-2.0 | General vision and language, February 2026; a `-Base` variant exists | **Recommended base** |
| `Qwen/Qwen3.5-4B` | 4.66 B | Apache-2.0 | Same, larger | Second option if the 2B model is not enough |
| `inclusionAI/UI-Venus-1.5-2B` | 2.44 B | Apache-2.0 | Already trained to locate things in interfaces (built on Qwen3-VL) | Alternative starting point for the pointing stage |
| `mPLUG/GUI-Owl-1.5-2B-Instruct` | 2.13 B | MIT | Same | Same |
| `Hcompany/Holo2-4B` | 4.44 B | Apache-2.0 | Same, 4B, publishes results on ScreenSpot-Pro | 4B ceiling reference |
| `vikhyatk/moondream2` | 1.93 B | Apache-2.0 | Ships region and point modules | Reference for how to build the coordinate head |
| `LiquidAI/d1-2B` | 1.92 B | `lfm1.0` (non-permissive) | Decision model: chooses and points in one pass; `d1-Omni-2B` also hears | Closest to what we want; **conflicts with the project license rule** (see below); measured before training, with adoption decided by the measurements |
| `RivianG/Qwen3.5-2B-Omni-Grounding-Decision` | 94 MB adapter | Apache-2.0 | Published 17 December 2026: Qwen3.5-2B with a LoRA, a pointing head and a decision head, with training code | Not a base: a public example, with code, of exactly this approach; quality unverified (0 downloads at the time) |

The LFM Open License v1.0 for `d1-2B` (read on 18 December 2026) is the Apache 2.0 text with a limit
on commercial use. You may use, modify and redistribute it free of charge, and commercial use is
allowed while the user bills less than US$10 million per year; above that, commercial use of the
model or a derivative work is not licensed. It is free for most users. It is not a permissive
license under the project rule, because a large company using Freefall with that model would need
an agreement with Liquid AI, and the condition travels with the weights and with anything derived
from them. Three paths: keep the rule; offer the model as an optional download with its notice,
keeping the default path permissive; or use it only for measurement. This is not legal advice.

**Project decision (18 December 2026):** the license does not rule out `d1-2B`. If pre-training
measurement shows it performs better than the Qwen path, the project adopts it. If the model is
distributed, or if anything trained on top of it is distributed, the obligations are to include a
copy of its license, preserve its notices, state what was modified, and state in the README that
the model has a commercial-use limit for companies with annual revenue of US$10 million or more.
Freefall's code license does not change.

Why Qwen3.5-2B if measurement does not favor `d1-2B`: permissive license (project rule), already
quantized in `models/`, the family most interface models were trained on, and 2B fits comfortably in
a 16 GB M1 alongside speech and the selector. Whether to start from Qwen3.5-2B or from a model
already trained on interfaces is decided by measurement before training, not by opinion.

## 3. The limiting factor: pixels on the Mac

Measured on this Mac: the 0.6B selector processes about 0.34 ms per prompt token on an M3 Pro.
Assuming cost grows with model size (an assumption that still needs measuring), that is about 1.3 ms
per token at 2B and 2.6 ms at 4.7B. An image is tokens: on the order of 250 for a 448 px crop and
1,500 for a full window at native resolution.

- A full window on every decision: 2 s or more. Not viable.
- A full window **once**, when speech starts, and cached (the key-value memory shared across the
  flow): paid while the person is still speaking.
- After that, only what changed, as small crops: tens of milliseconds each.
- The decision itself processes the few new words: on the order of 15 to 30 ms, plus the head.

With this design, a decision under 100 ms on the Mac is plausible; without it, not. The 86.6 ms per
click reported by the third-party prototype comes from a demo that clicks dots and does not state
the hardware it ran on.

## 4. Data

The hard part. Each example is: what was said up to that moment, what was visible, and the correct
action at that moment (almost always "not yet").

1. **Accessibility as teacher** (what is not as readily available elsewhere). Freefall already reads
   the frame and name of every control from any app. One screenshot plus that reading is a free
   labeled example: "press Export" -> the center of that frame. On system apps with test content
   and public sites; never on the user's screen.
2. **Generated pages** (`benchmark/sight/` and those in section 7 of [NEXT.md](NEXT.md)): clicks,
   drags, sliders, drawn menus, all moved by seed. Unlimited exact examples.
3. **Data already in the repository**: 3,571 Spanish commands and 3,238 English commands with their
   screen and correct element (`data/train`, `data/screens`), plus trigger data saying at which word
   a phrase becomes actionable. They provide the "when".
4. **Public element-grounding datasets** for what we do not generate. Candidates to review one by
   one, including license, before using any: OS-Atlas, ShowUI-desktop, AgentNet, GroundCUA.
   ScreenSpot-v2 and ScreenSpot-Pro are for evaluation only.
5. **Successful runs of our own** on test pages, as multi-step trajectories with their outcome.

User recordings remain evaluation-only.

## 5. Measurements (18 December 2026)

### 5.1 Untrained `d1-2B`: pointing and action selection

On an M3 Pro with 36 GB, using `LiquidAI/d1-2B-MLX-4bit` (1.35 GB) and `mlx-vlm` 0.8.5 in a
separate environment. The historical scripts as run are archived as `.py.txt` transcripts in
[documentation/benchmarks/2026-12-18/d1/](benchmarks/2026-12-18/d1/); see its
[README](benchmarks/2026-12-18/d1/README.md). They are not an active benchmark or safe to run.
Screenshots were not saved in the repository.

**Pointing.** 179 named controls in 11 real windows (Calculator, Settings, Finder, TextEdit, Maps,
and six public pages in Chrome). The correct answer is the frame accessibility provides, and a hit
means the center of the box falls inside it. One box question per control, one pass.

| Model | Longer image side | Hits | Median | Tokens |
|---|---:|---:|---:|---:|
| `d1-2B` | 512 px | 30/179 (17%) | 257 ms | 241 |
| `d1-2B` | 1,024 px | 103/179 (58%) | 780 ms | 673 |
| `d1-2B` | 1,536 px | 112/179 (63%) | 1,794 ms | 1,440 |
| Previous default pointer (`Hcompany/Holo-3.1-0.8B`, `runtime/vision.py`) | 1,024 px | 96/179 (54%) | 936 ms | - |
| `UI-Venus-1.5-2B` (6-bit, Apache-2.0) | 1,024 px | **135/179 (75%)** | 1,195 ms | - |
| `Holo2-4B` (4-bit, Apache-2.0) | 1,024 px | 111/179 (62%) | 2,044 ms | - |
| `Qwen3.5-2B` (4-bit, general, Apache-2.0) | 1,024 px | 85/179 (47%) | 1,155 ms | - |
| `GUI-Owl-1.5-2B` (4-bit, MIT) | 1,024 px | 80/179 (45%) | 1,155 ms | - |

On 18 December, the default pointer in `runtime/vision.py` changed to `UI-Venus-1.5-2B` at
`pointer_side: 1024` (`data/fast.yaml: vision.pointers`). Through the product path, with
transformers on this Mac's GPU, it scored 135/179 at 1,509 ms on the same controls.
`Hcompany/Holo-3.1-0.8B` remains selectable with `pointer_model`.

The last four models write coordinates as text. Their model cards do not say how to ask them: two
question formats and two ways of reading the numbers were tried for each on 45 controls, and the
full set was run with the best (`eval_point.py.txt`). With their native formats they may perform
better; GUI-Owl is the clearest candidate to be underestimated.

**Action selection.** 120 commands per language from the held-out set (seed 17), with the screen as
text and its 20 candidates, and a multiple-choice question: one of the elements, "wait", or "other".

| Model | Spanish | English | Median |
|---|---|---|---|
| `d1-2B`, untrained | 87/120 (72.5%); press-only 75/96 | 93/120 (77.5%); press-only 87/103 | 269 ms, 340 tokens |
| Untrained general models, measured earlier (`data/train/eval.base.*`) | 2% and 20% | 4% and 14% | 70 to 340 ms |
| Current trained selector (0.6B, 8 candidates) | 94.0% | 89.3% | 103 ms |

These rows do not measure exactly the same thing: one chooses an element, while the others compare
the written line. Use them to locate performance, not to subtract.

**What these numbers say.**

- For pointing as released, the best is `UI-Venus-1.5-2B`: 75% against 54% for the previous pointer,
  with Apache-2.0 and a similar time. Switching was a gain that needed no training, and the default
  pointer has now been switched; the product path measures 135/179 at 1,509 ms.
- None of them reaches what is needed, and all take around 1 s on a full window: the text-coordinate
  models because they also generate the numbers token by token.
- Two possible bases remain for the custom model: `d1-2B` (one pass, also chooses the action,
  fastest, 58% pointing) and `UI-Venus-1.5-2B` (best pointing, no license limit; it would need a
  coordinate head that classifies over a grid, such as a heatmap, so it does not write text).
  Pointing and when-to-act would be trained with both.
- Untrained, it is already by far the best starting point we measured for action selection, and it
  points slightly better and faster than the previous default pointer. As released, it replaces
  nothing: the trained selector is more accurate.
- A single model does both in one pass with a calibrated probability. That is the value.
- **The speed on this Mac is not what Liquid's model card reports.** Here it costs about 0.8 ms per
  text token and 1.2 ms per image token; the model card reports 18.6 ms per question and 53.5 ms per
  box on an M5 Pro with bf16 and compiled, about five times less. At this Mac's speed it does not
  beat the current selector (103 ms), and a box on the full window takes too long. Before training,
  that difference has to be explained: test bf16 and 8 bits, compilation, and the PyTorch path.
- For pointing, size matters: at 512 px it barely scores, and at 1,536 px it takes 1.8 s. This
  confirms section 3: crops of the relevant area, not the whole window.

### 5.2 Step 1 measured: `d1-2B` speed on this Mac

M3 Pro with 36 GB. `speed.py.txt` (MLX) and `speed_torch.py.txt` (PyTorch on the Mac GPU, bf16,
compiled, as the model card measures it). The PyTorch model had to be loaded with
`use_kernels=False` and without the `kernels` library, which at version 0.19.3 does not allow the
model code to be imported.

| How it runs | Small question | Choose a control (about 320 tokens) | Box on a 384-point crop (240 tokens) |
|---|---:|---:|---:|
| MLX, 4-bit | 51 ms | 267 ms, 58/80 | 255 ms, 46/84 |
| MLX, 8-bit | 51 ms | 265 ms, 55/80 | 255 ms, 44/84 |
| MLX, fp16 | 59 ms | 273 ms, 54/80 | 252 ms, 45/84 |
| PyTorch, bf16, compiled | 50 ms (55 ms uncompiled) | not measured | 267 ms, 53/84 |
| Model card (M5 Pro) | 18.6 ms | - | 53.5 ms |
| Step 1 requirement | 40 ms or less | - | 120 ms or less |

**Did not pass.** What was learned:

- The model card numbers are not reproduced on this machine by any path: 2.7 times slower on a small
  question and 5 times slower on a box. Quantization does not change speed, and compilation barely
  does.
- Cost is per token: about 0.8 ms. With the screen and question together in every call, choosing
  takes 265 ms against 103 ms for today's selector. As used, it is slower.
- Cropping reduces box time from 780 to 255 ms but does not increase accuracy (52% to 63% depending
  on the path, against 58% on the full window).
- The 600M variant could not be measured: `mlx-vlm` 0.8.5 does not support this kind of question for
  it.
- **What remains open:** a small question costs 50 ms. If the screen is processed once when speech
  starts and cached, each decision pays only for the new question, which is that order. The library
  does not offer this for the model (the language model does have its key-value cache); it must be
  written and measured. This is Step 1b, and without it no GPU is rented.

## 6. What to expect

- **Pointing, most likely:** high accuracy on generated pages and on apps whose accessibility
  reading was used for training, because that is what the model saw. Published small models report
  89% to 95% on ScreenSpot-v2 (section 10 of [RESEARCH.md](RESEARCH.md)); much less on
  ScreenSpot-Pro. A click that needs an image would drop from 0.7 to 1.2 s (cloud) to 150 to 400 ms,
  without the image leaving the Mac.
- **What it would fix:** drags, sliders and drawn menus, which fail today; with a closed loop, tasks
  such as a dashboard.
- **What it does not fix:** deciding what to do in a multi-step task. That remains the planner's
  job.
- **Biggest risk:** not generalizing beyond what it saw. The author of the third-party prototype
  says the same about theirs. The number that matters is on the generated set the training did not
  see and on apps not used for training.
- **Second risk:** real speed on the Mac. The pre-training measurements above resolve this before
  any money is spent.

## 7. Ordered steps (defined 18 December 2026)

Status: Step 1 did not pass (section 5.2). The next step is **Step 1b**: a decision with the screen
already processed and cached, measured with MLX. It passes if it takes 60 ms or less. If it does not
pass, the fallback options after the table apply.

The goal: an action decided on the Mac in under 100 ms while seeing the screen, without waiting for
the end of the sentence. Each step has a condition for moving to the next; if it is not met, say so
and change path instead of continuing.

Costs are estimates at current rental prices, not budgets. Renting a GPU requires maintainer
approval each time.

| Step | What | Where and cost | Pass condition |
|---|---|---|---|
| 1 | **Explain speed (did not pass).** `d1-2B` in bf16 and 8-bit in addition to 4-bit; compiled; through PyTorch on the Mac GPU as its model card measures it | Mac, free | A text question in 40 ms or less and a box on a 384 px crop in 120 ms or less |
| 1b | **Reuse processed screen state.** Process the screen once and keep its state; each decision pays only for the new question, measured with MLX | Mac, free | A decision in 60 ms or less |
| 2 | **Point with crops.** First a pass over the small window to locate the area, or the area proposed by what we already know (text read in 65 ms, accessibility frames); then the box on a 384 to 512 px crop. The same 179 controls | Mac, free | Higher accuracy than at 1,536 px (63%) in less than half the time |
| 3 | **Data factory.** Today's collector at scale: about 200 windows of apps and public pages (about 3,600 controls), seeded generated pages (tens of thousands), the about 6,800 commands with screens, and the "not yet" cuts. Whole apps and pages held out for evaluation | Mac, free | The held-out set shares no app or page with the training set |
| 4 | **Train choosing and pointing together** on `d1-2B` with an adapter. First read how Liquid trains its decision models and how the author who published an adapter on this model did it | Rented 24 GB GPU, with maintainer approval; 10 to 30 hours per run, estimated US$10 to US$25; with repetitions, US$50 to US$150 | Choosing: equal or better than 94.0% Spanish and 89.3% English; pointing: 85% or more in windows it did not see |
| 5 | **Decide on every word.** Ask at every stable partial, with "not yet" as the normal answer and "cancel" when a later word contradicts it; the screen state is processed once, when speech starts | Mac; if more training is needed, GPU, US$50 to US$150 | First action before the end of the sentence on commands that the model decides today (335 ms median after the end), with no more false triggers than today |
| 6 | **Integrate behind a setting:** rules, then this model for choosing, its box for drawn elements, and the planner only for tasks. At 4 bits, measured on a 16 GB M1. Each battery three times, plus the new generated set | Mac, free | No number in [NEXT.md](NEXT.md) worsens and vision drops from 0.7 to 1.2 s to under 300 ms |
| 7 | **Closed loop.** The result of each action and a crop of what changed return to the same model: drags, sliders, long tasks | GPU, US$100 to US$300 | Multi-step vision tasks and one long generated task |

If Step 1b does not pass, a 2B model is not the speed base on this Mac. The options are the 600M
variant of the same family (its model card shows it is considerably worse at decisions),
`Qwen3.5-2B` with custom heads, or a 0.6B-class model such as today's selector;
`UI-Venus-1.5-2B` stays for pointing only, and the 100 ms goal is recalculated.

With Step 1b resolved, 100 to 150 ms per decision is achievable on a Mac; a command decided by a
rule already takes 41 ms and that does not change.

Outside this plan, and cheaper: asking today's selector while the person is still speaking (section
6 of [NEXT.md](NEXT.md)). It is the largest speed gain that requires no training.
