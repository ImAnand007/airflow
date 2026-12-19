# Historical d1 benchmark source transcripts

These are historical source transcripts from the 18 December 2026 `d1-2B` measurements
described in [TRAINING_PLAN.md](../../../TRAINING_PLAN.md). They are kept for reference only,
are not an active benchmark, and are not maintained or run by the project.

The seven originals were renamed from `.py` to `.py.txt` so they cannot be imported, collected
by test tools, or triggered accidentally. Their contents are unchanged. They rely on
machine-specific or placeholder paths and external dependencies, including:

- macOS-only tools and frameworks: `AppKit`, `/usr/bin/open`, and `/usr/bin/osascript`.
- Placeholder repository, dataset, output, and argument paths (for example `<repo>`, `SET`,
  `DATA`, and `NAME`).
- `mlx-vlm`, `transformers`, `torch`, and `Pillow`, plus local model or held-out data files
  that are not included here.
- Model identifiers `LiquidAI/d1-2B-MLX-4bit` and `LiquidAI/d1-2B`.

Do not run these scripts. They launch and close real macOS applications, capture windows and
accessibility trees, write screenshots and case files, and may download model weights. Running
them changes the desktop and can use network and disk.

| File | Purpose |
| --- | --- |
| `collect.py.txt` | Collects window screenshots and accessibility targets. |
| `eval_d1.py.txt` | Points `d1-2B` at the collected controls. |
| `eval_holo.py.txt` | Runs the previous product pointer on the same controls. |
| `eval_point.py.txt` | Evaluates text-coordinate pointing models. |
| `eval_select.py.txt` | Evaluates untrained `d1-2B` action selection. |
| `speed.py.txt` | Measures MLX model variants and crops. |
| `speed_torch.py.txt` | Measures PyTorch on the Mac GPU. |
