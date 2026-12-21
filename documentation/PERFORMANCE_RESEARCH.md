# Performance research

Research measurements from 17 December 2026 on an Apple M3 Pro (36 GB, macOS 26.3.1),
offline, with no screen, microphone or network. Speech measurements use the 51 Rioplatense
recordings in `data/eval/live50.es.jsonl` (one speaker); selector measurements use 150 held-out
commands per language. These are single-speaker speech results on one laptop and a fixed
evaluation split, not population estimates.

Numbers in the Measured section were reproduced locally on that machine. Numbers marked
**external** come from papers, model cards or vendor reports and were not reproduced on this
Mac. The tables describe the research baseline; the text notes which findings have since
shipped. Remaining work is marked as future work. Licences and attribution for models and
packages are in [THIRD_PARTY.md](THIRD_PARTY.md); related context is in
[DECISIONS.md](DECISIONS.md), [MEMORY.md](MEMORY.md) and [LATER.md](LATER.md).

## Measured

### Speech: Parakeet TDT 0.6B v3 precision (51 recordings, Parakeet alone, no second hearing)

WER uses the benchmark's normalization (`L.fold`, words only). It is higher than product-level
WER because product transcriptions can pass through the second and third hearings.

| Variant | WER | Same transcript as bf16 | Re-decode, median of the 51 | Weights in memory | Process peak footprint |
|---|---:|---:|---:|---:|---:|
| bf16 baseline | 17.1% | 51/51 | 88 ms | 1196 MB | 2314 MB |
| **8-bit** (`nn.quantize`, Linear layers, group 64) | **16.7%** | **50/51** | **45 ms** | **714 MB** | **1354 MB** |
| 4-bit | 17.6% | 35/51 | 47 ms | 457 MB | 1100 MB |
| bf16, beam 4 | 20.8% | 33/51 | 150 ms | 1196 MB | 2320 MB |
| bf16, beam 4 + word boosting (verbs, apps, sites; weight 1.5) | 20.8% | 33/51 | 337 ms | 1196 MB | 2479 MB |
| bf16, beam 4 + word boosting (weight 3.0) | 22.2% | n/a | 368 ms | 1196 MB | 2532 MB |
| **8-bit + no tokens of non-Latin scripts** (1,720 of 8,192 tokens masked in the joint output) | **14.4%** | n/a | **45 ms** | 714 MB | n/a |

- 8-bit is effectively lossless on these recordings (the one difference is a correct "abrí"
  instead of "abrir") and halves every re-decode. 4-bit changes 16 of 51 transcripts and is
  not recommended. The shipped speech pack is 8-bit (`data/stt.yaml`,
  `transcription/packed.py`, `models/stt`); without the pack, published weights are quantized
  after loading.
- Beam search and `parakeet-mlx`'s beam word boosting are worse and slower here: they cut the
  last word ("pantall", "bater"). Negative result. The shipped hot-word bonus is a separate
  token-level bias (`transcription/bias.py`, `bias: 2` in `data/stt.yaml`), not beam-search
  word boosting.
- Four of the 51 transcripts came out in Cyrillic ("аврисафари", "ариме ютуб", "андагитхаб",
  "анда гуголь"). Masking non-Latin tokens removes all of them for free and lowers WER by 2.3
  points. The shipped default is `scripts: [latin]` in `data/stt.yaml`
  (`transcription/scripts.py`); declaring scripts per language pack remains future work.
- Where one re-decode goes (2.5 s of audio): bf16 encoder 69 ms + greedy loop 30 ms; 8-bit
  encoder 34 ms + greedy loop 20 ms. The greedy loop reads the GPU three times per frame
  (`argmax`, entropy, duration), which is most of its cost.
- The published checkpoint on disk is fp32 (2.3 GB). Saved as 8-bit it is about 0.72 GB
  (749 MB in the shipped pack, `data/models.lock.json`); loading fp32 also causes the
  transient peak above.

### Selector: decode loop and output vocabulary (150 held-out commands per language, `models/selector-06-heldout`)

| Variant | es exact | en exact | es median / p90 | en median / p90 | Same reply as baseline |
|---|---:|---:|---:|---:|---:|
| Baseline (`decide`: two `.item()` syncs and a full softmax per token) | 94.0% | 89.3% | 123 / 155 ms | 121 / 141 ms | |
| One sync per token, next step queued with `mx.async_eval`, log-prob from `logsumexp` | 94.0% | 89.3% | 106 / 121 ms | 104 / 117 ms | 100% / 100% |
| Same + output head restricted to 10,379 tokens (training commands, action verbs, 256 bytes) | 94.0% | 89.3% | **99 / 112 ms** | **93 / 107 ms** | 100% / 99.3% |

One sync per token, the queued next step and the `logsumexp` log-probability are implemented
in `action/mlx_selector.py` (`_decode_tokens`). The shipped selector pack is 6-bit. Restricting
the output head to the used vocabulary remains future work and needs a pinned test.
Restricting the tied input embedding too would free about 150 MB more but needs
re-tokenization with a fallback; not measured.

### Prefilter: vocabulary trimming of the fine-tuned e5-small (300 held-out commands per language)

| Variant | Parameters | fp16 file | Right element in the 8-element shortlist (es / en) | Time per command |
|---|---:|---:|---:|---:|
| Baseline | 117.7M | about 224 MB | 97.6% / 98.5% | 5.5 ms |
| Embedding rows kept for the 19,283 tokens the training data uses (others map to UNK) | 29.0M | about 55 MB | 97.6% / 98.1% | 5.5 ms |

The one lost English command is an unknown word mapped to UNK. Trimming the tokenizer itself
so unknown words fall back to smaller pieces (Ushio et al., EMNLP 2023) should close it; that
variant was not measured. The shipped prefilter is packed in 8 bits (about 150 MB) and runs on
MLX (`action/mlx_encoder.py`); embedding-row trimming is not implemented.

### Python itself

| What | Time | Peak footprint |
|---|---:|---:|
| Empty interpreter | 0 ms | 6 MB |
| `import runtime.live` | 28 ms | 13 MB |
| `import torch` | 483 ms | 148 MB |
| `import transformers` + `AutoModel` | 1038 ms | 171 MB |
| `import mlx_lm` (pulls transformers and torch) | 1170 ms | 182 MB |
| `import parakeet_mlx` | 138 ms | 37 MB |
| Rules (`Router.parse`), per command, 1,600 calls | 0.09 ms median, 0.37 ms p95 | |

In this measurement the rules take 0.09 ms of the 81 ms the first rule action takes after the
end of speech, and of the 379 ms a model takes. The interpreter is not where the time or the
memory goes.

### Dependencies

- `numba`, `llvmlite` and `scipy` (about 230 MB installed) are pulled by `mlx-whisper`, a
  default dependency. Its `timing.py` imports them at module top for word timestamps Freefall
  does not use.
- `torch`, `transformers` and `torchvision` are in the optional `full` group; `peft` is in
  `train`; `pytest`, `jiwer` and `rapidfuzz` (via `jiwer`) are development, benchmark or
  training only. `sympy`, `mpmath` and `networkx` arrive with torch; `accelerate` and
  `kernels` with the optional training and `full` sets. The release runtime excludes `torch`,
  and `tools/packaging/build_app.py` installs only the default dependency set, not the
  development environment.

## Source review (not timed here)

These observations come from reading the current source, not from benchmark runs where no
number is stated.

- **Readiness and waits.** `runtime/screencache.py` and `runtime/ready.py` now use
  accessibility notifications (`Observer.settle`, `wait_stable`) and reuse a recent snapshot
  while the app reports no change (`runtime/reuse.py`). Fixed pauses remain:
  `Session.settle_s = 0.35` after a replanning round and `chain_settle_s = 0.08` before chained
  lines (`runtime/session.py`), plus `pump(0.6)` and `pump(0.35)` recipe waits
  (`runtime/live.py`).
- **Pointer glide.** `keys.glide_to` still waits up to 180 ms (`data/fast.yaml: pointer.ms`)
  before a press, typing into a field, drag or menu. Overlapping the glide with the press or
  shortening it is future work.
- **Speech start.** `speech_started` reads the front tree with menus and primes the selector's
  prefilter on the listener thread (`runtime/live.py`), so decoding waits for that read and
  priming. Moving that work off the listener is future work.
- **End of speech.** The end-of-speech detector waits 400 ms of silence outside hold mode
  (`runtime/audio.py`); hold mode ends on key release.
- **Browser navigation.** Opening a page still forks `/usr/bin/osascript`
  (`runtime/executor.py`), measured earlier at 120-180 ms; an NSAppleScript test took 45 ms.
  In-process navigation remains future work because NSAppleScript requires the main thread.
- **Planner.** A task ships one stateless message per round (`planner_conversation: false`), so the
  prompt does not grow with the task; the per-task conversation that appends only new screen and
  history data is available through `runtime/conversation.py`, with `runtime/treediff.py` supplying
  a compact screen diff when it is smaller than the full screen. The connection is warmed while
  listening, at most once every five seconds (`runtime/service.py`). Task progress
  checks live in `runtime/progress/tracker.py`.
- **Model loading and memory.** Models load in parallel when the memory tier allows
  (`runtime/service.py`); always-loaded models are released after ten idle minutes and loaded
  again when listening starts (`data/fast.yaml: memory.idle_release_s`, `runtime/mem.py`).
  Optional pointer and second-hearing models load on demand under the memory policy in
  [MEMORY.md](MEMORY.md).

## External (not reproduced here)

- **Nemotron 3.5 ASR Streaming 0.6B** (NVIDIA): cache-aware FastConformer-RNNT, Spanish
  es-US / es-ES, with the language forceable through `target_lang`. Vendor FLEURS Spanish WER
  is 4.87 / 4.64 / 4.39 / 4.26 / 4.11 at 80 / 160 / 320 / 560 / 1120 ms chunks; Parakeet v3
  offline is 3.45 on the same set. A third-party MLX 8-bit port reports 733 MB and 14 ms per
  320 ms chunk on an M5 Pro. Not measured on Rioplatense speech or on this Mac. It would
  replace re-decoding and force the language at the input.
- **Canary-180M-Flash** (182M): vendor WER is 3.17 on MLS Spanish and 4.90 on Common Voice
  Spanish; int8 ONNX builds exist. A candidate to replace `whisper-large-v3-turbo` (2.4 GB) as
  the last-resort hearing.
- **Parakeet on the Neural Engine** (Core ML): about 36-66 MB of working memory, Swift only,
  batch; published notes report the M3 Pro compiler rejecting some encoders.
- **Agent-memory studies:** memory of past workflows reports +12 points on WebArena; systems
  where a small model writes a script that a local interpreter runs report 43x fewer input
  tokens and 5.7-13.4x lower latency. Accessibility-tree compression to 22% of the tokens
  reports +5.1 on OSWorld. These come from summaries, not from reading the papers in full.
- **MLX on Windows:** CPU wheels only; a CUDA backend is in development; no AMD, Intel or NPU
  support. On Windows the models need ONNX Runtime (DirectML, QNN) or llama.cpp (Vulkan, CUDA,
  CPU).

## Future work

The original research recommendations that have shipped are the 8-bit Parakeet pack, the
non-Latin script mask, the selector's single-sync decode loop, accessibility-driven waits and
read reuse, the MLX prefilter encoder, optional `full`/`train` dependency groups, planner
conversations with tree diffs, and connection warm-up. The remaining opportunities are below.
Gains are measured unless marked estimated.

| Change | Expected gain | Risk | Effort |
|---|---|---|---|
| Prefilter vocabulary trimming, with tokenizer fallback | Shrinks the fp16 file from about 224 MB to about 55 MB; English top-8 recall 98.5% to 98.1% without tokenizer trimming; effect on the shipped 8-bit pack not measured | low | days |
| Selector output head restricted to the used vocabulary | -7 to -11 ms per decision with the same accuracy on the held-out set | low (needs a pinned test) | a day |
| Remove remaining fixed settles, overlap the pointer glide, move speech-start priming off the listener | estimated hundreds of ms per multi-step task | medium | days |
| Runtime dependency cleanup: package or replace `mlx-whisper`'s timing imports | about 230 MB installed; -255 MB disk (external count) | low | hours |
| Port the remaining torch-only optional models (per-language second hearing and vision pointer) to MLX | -150 MB import and -680 MB disk once torch is gone | medium | days |
| In-process browser navigation through a main-thread NSAppleScript helper | 120-180 ms per page load to about 45 ms | medium | days |
| Prototype Nemotron 3.5 streaming with forced `es` / `en` against Parakeet on the 51 recordings | removes the re-decode loop if accuracy holds | medium | days |
| Routes compiled from verified planner runs, then a small local planner trained on them | offline tasks | high | weeks |

## Rewriting in another language

Not for speed or memory: Python's own share is 0.09 ms of logic and 6 MB of interpreter,
against 45-90 ms of speech decoding, about 100 ms of selector, the other app's accessibility
answers, fixed pauses and a planner round trip (about 465 ms in an earlier measurement). The
models cost the same from any language, and the GPU waits measured in Parakeet's loop are GPU
round trips, not interpreter time.

For Windows the decision that matters is the inference backend (MLX is Mac only for GPUs; ONNX
Runtime or llama.cpp elsewhere) and the platform layer behind the host protocols in
`runtime/host/` (UI Automation, input, capture). Both backends are C/C++ libraries with
official Python bindings; from Go they need cgo, which removes Go's simple cross-compilation.
A compiled language does help with packaging (one binary instead of a 1.3 GB environment),
start-up, threads without the GIL, and OS event callbacks. If that is ever needed, small
native helpers per platform behind the existing contracts, or Rust for the whole engine (ONNX
Runtime, llama.cpp, Windows and Objective-C crates), fit better than Go.
