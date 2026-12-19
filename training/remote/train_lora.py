"""LoRA-train the selector on a rented GPU (PyTorch + PEFT), then evaluate it on the held-out set.

    python train_lora.py --data . --model Qwen/Qwen3-1.7B --out out --epochs 2

Same data and same prompt as the MLX path: data/public/selector.{train,valid}.jsonl and
heldout.<lang>.jsonl (training/public.py: nothing of the user's is in them). The loss is on the
reply only. Writes out/adapter (the LoRA weights, a few tens of MB), out/log.json (loss curve,
speed, wall time) and out/eval.json (exact-match accuracy per language on the held-out screens).
"""
import argparse, json, math, os, random, time

import torch
from peft import LoraConfig, get_peft_model
from transformers import AutoModelForCausalLM, AutoTokenizer


def read(path, limit=0):
    rows = [json.loads(l) for l in open(path, encoding="utf-8")]
    return rows[:limit] if limit else rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=".")
    ap.add_argument("--model", default="Qwen/Qwen3-1.7B")
    ap.add_argument("--out", default="out")
    ap.add_argument("--epochs", type=float, default=2.0)
    ap.add_argument("--batch", type=int, default=16, help="most examples in one batch")
    ap.add_argument("--token-budget", type=int, default=12000, help="most tokens (padded) in one batch")
    ap.add_argument("--lr", type=float, default=2e-4)
    ap.add_argument("--rank", type=int, default=16)
    ap.add_argument("--max-len", type=int, default=1536)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--eval-limit", type=int, default=600, help="held-out examples per language")
    ap.add_argument("--device", default="cuda", help="cuda, or mps / cpu for a local smoke test")
    ap.add_argument("--no-checkpointing", action="store_true", help="keep every activation (faster, much more memory)")
    ap.add_argument("--max-minutes", type=float, default=0.0, help="stop training after this long, save and evaluate (a rented machine has a budget)")
    a = ap.parse_args()
    random.seed(0); torch.manual_seed(0)
    os.makedirs(a.out, exist_ok=True)
    tok = AutoTokenizer.from_pretrained(a.model)
    tok.padding_side = "right"
    end = tok.convert_tokens_to_ids("<|im_end|>")
    pad = tok.pad_token_id if tok.pad_token_id is not None else end
    dev = torch.device(a.device)
    cuda = dev.type == "cuda"
    model = AutoModelForCausalLM.from_pretrained(a.model, dtype=torch.bfloat16 if cuda else torch.float32).to(dev)
    model = get_peft_model(model, LoraConfig(r=a.rank, lora_alpha=2 * a.rank, lora_dropout=0.0, task_type="CAUSAL_LM",
                                             target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]))
    model.print_trainable_parameters()

    def prompt_ids(r):
        text = tok.apply_chat_template(r["messages"], tokenize=False, add_generation_prompt=True, enable_thinking=False)
        return tok.encode(text, add_special_tokens=False)

    def encode(r):
        p = prompt_ids(r)
        y = tok.encode(r["completion"], add_special_tokens=False) + [end]
        if len(p) + len(y) > a.max_len:
            return None
        return p, y

    train = [e for e in (encode(r) for r in read(os.path.join(a.data, "selector.train.jsonl"), a.limit)) if e]
    valid = [e for e in (encode(r) for r in read(os.path.join(a.data, "selector.valid.jsonl"))) if e]
    lens = sorted(len(p) + len(y) for p, y in train)
    print(f"{len(train)} training examples, {len(valid)} validation; tokens: median {lens[len(lens) // 2]}, max {lens[-1]}", flush=True)

    def batch(items):
        L = max(len(p) + len(y) for p, y in items)
        ids = torch.full((len(items), L), pad, dtype=torch.long)
        labels = torch.full((len(items), L), -100, dtype=torch.long)
        att = torch.zeros((len(items), L), dtype=torch.long)
        for i, (p, y) in enumerate(items):
            n = len(p) + len(y)
            ids[i, :n] = torch.tensor(p + y); labels[i, len(p):n] = torch.tensor(y); att[i, :n] = 1
        return ids.to(dev), att.to(dev), labels.to(dev)

    inner = model.get_base_model()          # the causal LM with the LoRA layers in place
    if not a.no_checkpointing:
        # Without this, the activations of every layer are kept for the backward pass: about 2.5 MB
        # per token for this model, so a 6,000-token batch does not fit in 24 GB.
        inner.gradient_checkpointing_enable()
        inner.enable_input_require_grads()
    inner.config.use_cache = False

    def loss_of(items):
        """Cross-entropy on the reply tokens only. The output layer (about 150,000 words wide)
        runs just on the positions that predict a reply token, not on the whole prompt."""
        ids, att, labels = batch(items)
        with torch.autocast("cuda", dtype=torch.bfloat16, enabled=cuda):
            h = inner.model(input_ids=ids, attention_mask=att).last_hidden_state
            keep = labels[:, 1:] != -100
            logits = inner.lm_head(h[:, :-1][keep])
        return torch.nn.functional.cross_entropy(logits.float(), labels[:, 1:][keep])

    # batches of similar length under a token budget: many short examples or few long ones
    order = sorted(range(len(train)), key=lambda i: len(train[i][0]) + len(train[i][1]))
    buckets, cur = [], []
    for i in order:
        n = len(train[i][0]) + len(train[i][1])
        if cur and ((len(cur) + 1) * n > a.token_budget or len(cur) >= a.batch):
            buckets.append(cur); cur = []
        cur.append(i)
    if cur:
        buckets.append(cur)
    steps = math.ceil(len(buckets) * a.epochs)
    print(f"{len(buckets)} batches per epoch (token budget {a.token_budget}), {steps} steps", flush=True)
    opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=a.lr, weight_decay=0.0)
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: min(1.0, (s + 1) / 50) * (0.1 + 0.9 * 0.5 * (1 + math.cos(math.pi * min(s, steps) / steps))))
    log, t0, run, step, splits = {"args": vars(a), "reports": []}, time.time(), [], 0, [0]

    def backward(idx, scale=1.0):
        """Loss and gradients for a batch. A batch that does not fit is split in two and retried,
        so a wrong guess about memory costs time, never the run."""
        try:
            loss = loss_of([train[i] for i in idx]) * scale
            loss.backward()
            return loss.item()
        except torch.OutOfMemoryError:
            if len(idx) == 1:
                raise
        # The retry happens out here, not inside the `except`: while an exception is being
        # handled its traceback keeps the failed batch's tensors alive, and the halves would
        # be asked to fit next to them (that is how a run on an 80 GB card died at 79 GB).
        import gc
        splits[0] += 1
        gc.collect()
        torch.cuda.empty_cache()
        half = len(idx) // 2
        return backward(idx[:half], scale * half / len(idx)) + backward(idx[half:], scale * (len(idx) - half) / len(idx))

    model.train()
    while step < steps:
        random.shuffle(buckets)
        for b in buckets:
            if step >= steps:
                break
            loss = backward(b)
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step(); sched.step(); opt.zero_grad(set_to_none=True)
            run.append(loss); step += 1
            if step % 25 == 0 or step == steps:
                rep = {"step": step, "of": steps, "train_loss": round(sum(run) / len(run), 4), "seconds": round(time.time() - t0),
                       "steps_per_s": round(step / (time.time() - t0), 2), "splits": splits[0],
                       "peak_gb": round(torch.cuda.max_memory_allocated() / 1e9, 1) if cuda else None}
                run = []
                if step % 250 == 0 or step == steps:
                    model.eval()
                    with torch.no_grad():
                        v = [loss_of(valid[i:i + a.batch]).item() for i in range(0, len(valid), a.batch)]
                    rep["val_loss"] = round(sum(v) / len(v), 4)
                    model.train()
                    model.save_pretrained(os.path.join(a.out, "adapter"))
                log["reports"].append(rep)
                print("  ".join(f"{k} {v}" for k, v in rep.items()), flush=True)
            if a.max_minutes and time.time() - t0 > a.max_minutes * 60:
                print(f"time limit of {a.max_minutes} min reached at step {step} of {steps}", flush=True)
                steps = step                      # ends both loops; the adapter is saved and evaluated below
                break
    model.save_pretrained(os.path.join(a.out, "adapter"))
    log["seconds"] = round(time.time() - t0)
    json.dump(log, open(os.path.join(a.out, "log.json"), "w"), indent=1)

    # ---- held-out screens: exact match of the action lines, greedy decoding
    model.eval()
    tok.padding_side = "left"
    report = {}
    for path in sorted(p for p in os.listdir(a.data) if p.startswith("heldout.")):
        code = path.split(".")[1]
        rows = read(os.path.join(a.data, path))
        rows = rows[:: max(1, len(rows) // a.eval_limit)][: a.eval_limit]
        ok, by_kind, ok_listed, misses = [], {}, [], []
        for i in range(0, len(rows), 32):
            part = rows[i:i + 32]
            ps = [prompt_ids(r) for r in part]
            L = max(map(len, ps))
            ids = torch.full((len(ps), L), pad, dtype=torch.long); att = torch.zeros((len(ps), L), dtype=torch.long)
            for j, p in enumerate(ps):
                ids[j, L - len(p):] = torch.tensor(p); att[j, L - len(p):] = 1
            with torch.no_grad(), torch.autocast("cuda", dtype=torch.bfloat16, enabled=cuda):
                out = model.generate(input_ids=ids.to(dev), attention_mask=att.to(dev), max_new_tokens=48, do_sample=False,
                                     eos_token_id=end, pad_token_id=pad)
            for r, o in zip(part, out):
                text = tok.decode(o[L:], skip_special_tokens=True).strip()
                good = [l.strip() for l in text.splitlines() if l.strip()] == r["completion"].split("\n")
                ok.append(good); by_kind.setdefault(r["kind"], []).append(good)
                if r["kind"] == "full" and r.get("gold_in_list"):
                    ok_listed.append(good)
                if not good and len(misses) < 15:
                    misses.append({"say": r["say"], "want": r["completion"], "got": text[:100], "in_list": r.get("gold_in_list")})
        mean = lambda v: round(sum(v) / max(1, len(v)), 4)
        report[code] = {"n": len(rows), "exact": mean(ok), "by_kind": {k: mean(v) for k, v in by_kind.items()},
                        "exact_when_listed": mean(ok_listed), "misses": misses}
        print(code, {k: v for k, v in report[code].items() if k != "misses"}, flush=True)
    json.dump(report, open(os.path.join(a.out, "eval.json"), "w"), ensure_ascii=False, indent=1)
    print(f"done: trained in {log['seconds']} s", flush=True)


if __name__ == "__main__":
    main()
