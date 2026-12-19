"""LoRA-train the local selector with MLX, on this Mac.

    python -m training.train_selector --model mlx-community/Qwen3-1.7B-4bit --out adapters/selector --iters 2500

Reads data/train/selector.{train,valid}.jsonl (training/build.py): a shortlist of the screen,
the command, and the action lines to reply with. The loss is on the reply only. Writes the
adapter and train_log.json (loss curve, tokens per second, wall time).
"""
from __future__ import annotations

import argparse
import json
import os
import time

from runtime.axtree import ROOT

DATA = os.path.join(ROOT, "data", "train")


class Examples:
    """(tokens, offset of the reply) per example; tokenized on first use."""

    def __init__(self, rows, tok):
        self.tok, self.rows = tok, rows
        self.items = [None] * len(rows)
        self.end = tok.convert_tokens_to_ids("<|im_end|>")

    def _make(self, r):
        prompt = self.tok.apply_chat_template(r["messages"], tokenize=False, add_generation_prompt=True, enable_thinking=False)
        p = self.tok.encode(prompt, add_special_tokens=False)
        return (p + self.tok.encode(r["completion"], add_special_tokens=False) + [self.end], len(p))

    def __getitem__(self, i):
        if self.items[i] is None:
            self.items[i] = self._make(self.rows[i])
        return self.items[i]

    def __len__(self):
        return len(self.rows)


REPLY_WINDOW = 64       # longest reply, in tokens, that the loss looks at


def reply_loss(model, batch, lengths):
    """Cross-entropy on the reply only. The vocabulary has about 150,000 entries, so logits for
    every position of a batch of long prompts take gigabytes; the output layer runs only over
    the positions that predict each row's reply (gathered per row with array operations,
    because the training step is compiled)."""
    import mlx.core as mx
    import mlx.nn as nn
    inputs, targets = batch[:, :-1], batch[:, 1:]
    hidden = model.model(inputs)
    B, T, D = hidden.shape
    pos = lengths[:, 0:1] - 1 + mx.arange(REPLY_WINDOW)[None, :]        # position p predicts token p + 1
    mask = pos <= lengths[:, 1:] - 2
    idx = mx.minimum(pos, T - 1)
    h = mx.take_along_axis(hidden, mx.broadcast_to(idx[:, :, None], (B, REPLY_WINDOW, D)), axis=1)
    logits = model.model.embed_tokens.as_linear(h) if model.args.tie_word_embeddings else model.lm_head(h)
    ce = nn.losses.cross_entropy(logits, mx.take_along_axis(targets, idx, axis=1)) * mask
    ntoks = mask.sum()
    return ce.astype(mx.float32).sum() / ntoks, ntoks


def read(name, limit=0):
    with open(os.path.join(DATA, name), encoding="utf-8") as f:
        rows = [json.loads(l) for l in f]
    return rows[:limit] if limit else rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m training.train_selector")
    ap.add_argument("--model", default="mlx-community/Qwen3-1.7B-4bit")
    ap.add_argument("--out", default="adapters/selector")
    ap.add_argument("--iters", type=int, default=2500)
    ap.add_argument("--batch", type=int, default=4)
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--rank", type=int, default=16)
    ap.add_argument("--layers", type=int, default=28, help="how many of the last blocks get LoRA layers")
    ap.add_argument("--limit", type=int, default=0, help="use only this many training examples")
    ap.add_argument("--eval-every", type=int, default=500)
    ap.add_argument("--grad-checkpoint", action="store_true", help="less memory, somewhat slower")
    ap.add_argument("--max-chars", type=int, default=2600, help="drop training examples whose prompt is longer than this")
    a = ap.parse_args(argv)

    import mlx.optimizers as optim
    from mlx_lm import load
    from mlx_lm.tuner.trainer import TrainingArgs, train
    from mlx_lm.tuner.utils import linear_to_lora_layers, print_trainable_parameters

    out = a.out if os.path.isabs(a.out) else os.path.join(ROOT, a.out)
    os.makedirs(out, exist_ok=True)
    model, tok = load(a.model)
    model.freeze()
    cfg = {"rank": a.rank, "scale": 20.0, "dropout": 0.0}
    linear_to_lora_layers(model, a.layers, cfg)
    print_trainable_parameters(model)
    with open(os.path.join(out, "adapter_config.json"), "w") as f:
        json.dump({"fine_tune_type": "lora", "num_layers": a.layers, "lora_parameters": cfg, "model": a.model}, f, indent=1)

    rows = read("selector.train.jsonl", a.limit)
    short = [r for r in rows if len(r["messages"][1]["content"]) <= a.max_chars]      # long shortlists cost memory and time
    print(f"{len(rows) - len(short)} of {len(rows)} examples dropped for being longer than {a.max_chars} characters")
    train_ds = Examples(short, tok)
    valid_ds = Examples(read("selector.valid.jsonl"), tok)
    lens = sorted(len(train_ds[i][0]) for i in range(0, len(train_ds), max(1, len(train_ds) // 300)))
    print(f"{len(train_ds)} training examples, {len(valid_ds)} validation; tokens per example: median {lens[len(lens) // 2]}, max {lens[-1]}", flush=True)

    log = {"model": a.model, "args": vars(a), "reports": []}
    t0 = time.time()

    class CB:
        def on_train_loss_report(self, info):
            log["reports"].append({"t": round(time.time() - t0), **{k: (round(v, 4) if isinstance(v, float) else v) for k, v in info.items()}})
            print(f"iter {info['iteration']:5d}  loss {info['train_loss']:.4f}  {info.get('tokens_per_second', 0):.0f} tok/s  "
                  f"{info.get('iterations_per_second', 0):.2f} it/s  peak {info.get('peak_memory', 0):.1f} GB  {time.time() - t0:.0f} s", flush=True)

        def on_val_loss_report(self, info):
            log["reports"].append({"t": round(time.time() - t0), **{k: (round(v, 4) if isinstance(v, float) else v) for k, v in info.items()}})
            print(f"iter {info['iteration']:5d}  VALID loss {info['val_loss']:.4f}", flush=True)

    opt = optim.AdamW(learning_rate=optim.cosine_decay(a.lr, a.iters, a.lr * 0.1), weight_decay=0.0)
    args = TrainingArgs(batch_size=a.batch, iters=a.iters, val_batches=20, steps_per_report=25, steps_per_eval=a.eval_every,
                        steps_per_save=250, max_seq_length=1536, adapter_file=os.path.join(out, "adapters.safetensors"),
                        grad_checkpoint=a.grad_checkpoint)
    train(model, opt, train_ds, valid_ds, args=args, loss=reply_loss, training_callback=CB())
    log["seconds"] = round(time.time() - t0)
    with open(os.path.join(out, "train_log.json"), "w") as f:
        json.dump(log, f, indent=1)
    print(f"done in {log['seconds']} s -> {os.path.relpath(out, ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
