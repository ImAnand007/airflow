# Freefall streaming experiments

These optional benchmarks use synthetic windows. They never capture the desktop,
dispatch actions, train a model or call a planner. Run them from the repository
root. The normal test suite needs no checkpoint. The frozen probe is a separate
manual measurement.

## 1. Observation cadence

```sh
.venv/bin/python -m benchmark.streaming.cadence
```

Inspect one seed and all six families. Frames arrive on a simulated 100 ms grid
over three seconds. The benchmark uses the runtime pacing and change gate,
a 64 × 48 grayscale thumbnail, a change threshold of 2, a 3 s heartbeat
and duplicate suppression. It compares thumbnail bytes before encoding.
An observed transition requires a change in ground-truth availability between
retained observations before the next transition. Availability is a scoring
label. Delays exclude missed transitions, capture, computation and transport.
Brief dialogs deliberately fit between the first two one-second samples.

## 2. Frozen dialog probe

The optional `full` environment used for the measurement had Python 3.12,
PyTorch 2.15.0, Transformers 5.27.1, Pillow 13.0.0 and safetensors 0.8.0.
Transformers model internals and font rendering can differ by version.
Use a previously authorized local copy of the
[pinned checkpoint](https://huggingface.co/nullptr04/NightWatch-0.8B/tree/133f968a6ef17e93e999c219c37c660305e6e89a)
including processor, tokenizer, configuration, backbone and readout files.
The loader uses local weights and the installed Qwen3.5 implementation.
It does not execute code from the checkpoint.

```sh
nice -n 15 env OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  MKL_NUM_THREADS=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
  HF_HUB_DISABLE_TELEMETRY=1 TOKENIZERS_PARALLELISM=false \
  .venv/bin/python -m benchmark.frozen --directory models/nightwatch
```

The six 384 × 256 pairs have English and Spanish interface text. They test
three modal appearances, an unchanged window, a file list update and a
selection change. The fixed English prompt and image order are shared across
all cases. Time includes preprocessing and inference, excluding model loading.
The probe runs one pair at a time in BF16 on one CPU thread. Full attention
sees every present key in the pair. The last hidden state is projected onto
the A and B readout rows in float32 and temperature-scaled before softmax.

In the JSON, `compare` holds every proposal for inspection. `visual_change`
holds on any detected change. `probability` holds at a dialog probability of
0.5 or higher and on invalid scores. None of these rules authorizes a click.
As a post hoc check, measure the changed bounding box as a fraction of the
thumbnail area. A quarter-frame cutoff also separates these six pairs.
This threshold needs independent evaluation.

```sh
.venv/bin/python - <<'PY'
from benchmark.screenprobe import cases
from runtime.frames.encode import grayscale_thumbnail
from runtime.frames.gate import ChangeGate
from runtime.frames.policy import policy_for
import json
results = []
for case in cases():
    gate = ChangeGate(policy_for(), clock=lambda: 0.0)
    gate.decide(grayscale_thumbnail(case.previous, 160, 0.0))
    current = grayscale_thumbnail(case.current, 160, 0.0)
    box = gate.decide(current).changed_box
    left, top, right, bottom = box or (0, 0, 0, 0)
    fraction = (right-left)*(bottom-top) / (current.size[0]*current.size[1])
    results.append(dict(name=case.name, dialog=case.dialog, size=current.size, box=box, fraction=fraction, veto=fraction>=0.25))
print(json.dumps(results, indent=2))
PY
```

The [D3 prompt fixture](../frozen/dialog.txt) adapts the
[format](https://huggingface.co/nullptr04/NightWatch-0.8B/blob/133f968a6ef17e93e999c219c37c660305e6e89a/d3_format.py)
and the [dialog example](https://huggingface.co/nullptr04/NightWatch-0.8B/blob/133f968a6ef17e93e999c219c37c660305e6e89a/README.md)
into one rendered two-image input. The loader restores two terminal newlines.
The [upstream notice](https://huggingface.co/nullptr04/NightWatch-0.8B/blob/133f968a6ef17e93e999c219c37c660305e6e89a/NOTICE)
credits d3-lite (Decision 3.0), Copyright 2026 vLLM Semantic Router Team,
built on Qwen/Qwen3.5-0.8B under Apache-2.0.

## 3. Timing controls without training

```sh
.venv/bin/python -m benchmark.streaming.replay
```

The default compares 1,000 and 100 ms. Reproduce the five-interval sweep with

```sh
.venv/bin/python - <<'PY'
import json
from dataclasses import asdict

from benchmark.streaming.replay import build_report

report = build_report(gaps_in_ms=(1000, 500, 300, 200, 100))
print(json.dumps(asdict(report), indent=2))
PY
```

Each of 60 seeds supplies five episodes where the initial target is available.
Delayed enablement is ineligible because no press can be planned initially.
Every source tick is a hypothetical deadline for the same pending press.
All rules suppress stopped deadlines. The other choices are unconditional
proposal, exact target crop equality against the first observation, and
permanent suppression after any observed whole-frame difference.
`unsafe_dispatches` counts proposals while the target is unavailable **before**
executor revalidation. `missed_valid` counts vetoes while available.
The 9,000 deadlines are correlated within the 300 episodes.

The static target box and time grid make exact matching unusually favorable.
It cannot establish document identity or detect every occlusion. No runtime
behavior changes. A learned timing policy remains unevaluated.
