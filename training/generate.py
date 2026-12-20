"""Generate spoken commands for the saved screens with a teacher model, and validate them.

    python -m training.generate --lang es --lang en --per-screen 150

For each screen the teacher (DeepSeek through OpenRouter by default) sees the PRIVATE form of
the element list and writes commands a person could say there, each with its action lines.
Everything it returns is validated against the screen: every #N must exist, the verb must be
allowed for that element, key combos must parse. What fails is dropped and counted.

Rows are hidden from the teacher (they are the user's content), so commands that target a row
by name are made locally from the pack's `templates.row` phrases.

Output: data/train/commands.<lang>.jsonl, one {"screen", "split", "lang", "say", "do", "src"}
per line. Costs are added to logs/usage.jsonl and printed.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import os
import random
import re
import time

import httpx

from runtime import keys
from runtime import lang as L
from runtime.actions import ParseError, parse_line
from runtime.axtree import ROOT
from runtime.planner import PROVIDERS, USAGE_LOG

from . import screens

OUT = os.path.join(ROOT, "data", "train")
PRESSABLE = {"button", "link", "checkbox", "radio", "popup", "menubutton", "tab", "disclosure", "menu", "switch",
             "row", "cell", "slider", "stepper", "dockitem", "colorwell", "combobox"}
TYPABLE = {"textfield", "textarea", "searchfield", "combobox"}

PROMPT = """You write training data for a voice assistant that controls a Mac.

Below is the list of UI elements of the app in front (its UI language may differ from the spoken language). Write {n} different things a person could SAY in {language} to do something on THIS screen, each with the action lines that do it.

Action lines:
press #N                press the element or menu item with that id
type #N "text"          type text into a text field / search field / text area
key combo               a key or shortcut: enter, escape, tab, cmd+f ...
confirm "question"      ask first (question in {language}); required before pressing anything that sends, deletes or pays

Rules:
- Use only ids that appear in the list. 1 to 3 action lines per command. Prefer `press #N` on a menu item over its `key` shortcut.
- The commands must be spoken language, the way people really talk: short, informal, varied. {style}
- Do not read labels out literally every time: paraphrase, use synonyms, describe the element by what it does. Some commands should be vague but still unambiguous on this screen.
- Cover many different elements: buttons, links, fields, menu items. For text fields, invent realistic text to type.
- Never mention ids. Never use an element marked "disabled".
- {focus}

Reply with JSON lines only, one object per line, no markdown:
{{"say": "...", "do": ["press #12"]}}

Elements:
{elements}"""

FOCUS = ["Spread the commands evenly over the whole list.",
         "Favor elements in the first half of the list.",
         "Favor elements in the second half of the list, including menu items.",
         "Favor menu items (lines starting with `menu`).",
         "Favor text fields, search and navigation.",
         "Include commands that combine two steps (e.g. focus a field and type, or type then press enter)."]


def validate(cmd: dict, snap) -> tuple[bool, str]:
    say, do = cmd.get("say"), cmd.get("do")
    if not isinstance(say, str) or not say.strip() or not isinstance(do, list) or not 1 <= len(do) <= 3:
        return False, "shape"
    if re.search(r"#\d+", say):
        return False, "id in say"
    seen_confirm = False
    for i, line in enumerate(do):
        try:
            a = parse_line(line) if isinstance(line, str) else None
        except ParseError:
            return False, "parse"
        if a is None or a.verb not in ("press", "type", "key", "confirm"):
            return False, "verb"
        if a.verb == "confirm":
            if i != 0 or len(do) == 1:
                return False, "confirm position"
            seen_confirm = True
            continue
        if a.verb == "key":
            try:
                keys.parse_combo(a.text)
            except keys.KeyError_:
                return False, "key"
            continue
        el = snap.get(a.target) if a.target is not None else None
        if a.verb == "press":
            if el is None or not el.enabled or el.kind not in PRESSABLE:
                return False, "press target"
        if a.verb == "type":
            if a.target is None:
                if i == 0:
                    return False, "type without target"
            elif el is None or el.secure or el.kind not in TYPABLE or not el.enabled:
                return False, "type target"
    from runtime.safety import classify
    risky = any((r := classify(parse_line(l), snap)) is not None and r.kind in ("send", "delete", "pay") for l in do if not l.startswith("confirm"))
    if risky and not seen_confirm:
        return False, "missing confirm"
    return True, ""


def ask(http, key, model, prompt, temperature=1.0) -> tuple[str, dict]:
    p = PROVIDERS["openrouter"]
    for attempt in range(4):
        try:
            r = http.post(p["base_url"] + "/chat/completions", timeout=120,
                          headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                          json={"model": model, "temperature": temperature, "max_tokens": 3500,
                                "usage": {"include": True}, "reasoning": {"enabled": False},
                                "messages": [{"role": "user", "content": prompt}]})
            if r.status_code == 200:
                d = r.json()
                return d["choices"][0]["message"]["content"] or "", d.get("usage") or {}
            if r.status_code in (402, 401):
                raise RuntimeError(f"OpenRouter HTTP {r.status_code}: {r.text[:200]}")
        except httpx.HTTPError:
            pass
        time.sleep(2 * (attempt + 1))
    return "", {}


def row_commands(meta: dict, snap, pack, rng, limit: int = 10) -> list[dict]:
    phrases = (pack.fast.get("templates") or {}).get("row") or []
    rows = [e for e in snap.elements if e.kind in ("row", "cell") and e.label and e.enabled and len(e.label) <= 40 and " | " not in e.label]
    rng.shuffle(rows)
    return [{"say": rng.choice(phrases).format(label=e.label), "do": [f"press #{e.id}"], "src": "template"} for e in rows[:limit]] if phrases else []


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m training.generate")
    ap.add_argument("--lang", action="append")
    ap.add_argument("--per-screen", type=int, default=150, help="commands to ask for per screen and language")
    ap.add_argument("--batch", type=int, default=25, help="commands per teacher call")
    # Not the runtime's model id: that one goes through the fastest provider, fifteen times the
    # price, and a teacher run is thousands of calls with nobody waiting for each one.
    ap.add_argument("--model", default="deepseek/deepseek-v4.1-flash-1214")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--only", action="append")
    ap.add_argument("--max-usd", type=float, default=5.0, help="stop asking once this much was spent in this run")
    a = ap.parse_args(argv)
    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        raise SystemExit("OPENROUTER_API_KEY is not set")
    os.makedirs(OUT, exist_ok=True)
    rng = random.Random(0)
    scr = screens.all_screens()
    if a.only:
        scr = [s for s in scr if any(s[0]["id"].startswith(p) for p in a.only)]
    http = httpx.Client()
    total = {"calls": 0, "cost": 0.0, "kept": 0, "dropped": 0, "why": {}}
    for code in a.lang or [c for c in L.available() if L.load(c).fast.get("teacher_styles")]:
        pack = L.load(code)
        styles = (pack.fast.get("teacher_styles") or [""])
        jobs = []
        for meta, snap in scr:
            n_el = sum(1 for e in snap.elements if e.enabled and e.kind in PRESSABLE | TYPABLE)
            want = min(a.per_screen, max(a.batch, 3 * n_el))
            elements = snap.serialize(private=True, **screens.COMPACT)
            for k in range(-(-want // a.batch)):
                prompt = PROMPT.format(n=a.batch, language=pack.name, style=rng.choice(styles),
                                       focus=FOCUS[k % len(FOCUS)], elements=elements)
                jobs.append((meta, snap, prompt))
        out_path = os.path.join(OUT, f"commands.{code}.jsonl")
        seen: set = set()
        kept = []
        t0 = time.time()
        with cf.ThreadPoolExecutor(a.workers) as pool:
            futs = {}
            for j in jobs:
                futs[pool.submit(ask, http, key, a.model, j[2])] = j
            for fut in cf.as_completed(futs):
                meta, snap, _ = futs[fut]
                try:
                    text, usage = fut.result()
                except RuntimeError as e:
                    print("stopped:", e)
                    break
                total["calls"] += 1
                total["cost"] += float(usage.get("cost") or 0.0)
                for line in text.splitlines():
                    line = line.strip().rstrip(",")
                    if not line.startswith("{"):
                        continue
                    try:
                        cmd = json.loads(line)
                    except ValueError:
                        total["dropped"] += 1
                        total["why"]["json"] = total["why"].get("json", 0) + 1
                        continue
                    ok, why = validate(cmd, snap)
                    k = (meta["id"], L.fold(str(cmd.get("say", ""))))
                    if ok and k in seen:
                        ok, why = False, "duplicate"
                    if not ok:
                        total["dropped"] += 1
                        total["why"][why] = total["why"].get(why, 0) + 1
                        continue
                    seen.add(k)
                    kept.append({"screen": meta["id"], "split": meta["split"], "lang": code,
                                 "say": cmd["say"].strip(), "do": cmd["do"], "src": "teacher"})
                if total["cost"] > a.max_usd:
                    print(f"budget of ${a.max_usd} for this run reached; stopping")
                    for f in futs:
                        f.cancel()
                    break
        for meta, snap in scr:
            for cmd in row_commands(meta, snap, pack, rng):
                ok, _ = validate(cmd, snap)
                if ok and (meta["id"], L.fold(cmd["say"])) not in seen:
                    kept.append({"screen": meta["id"], "split": meta["split"], "lang": code, **cmd})
        if a.only and os.path.exists(out_path):
            # A run for some screens keeps what was already written for the others.
            done_here = {meta["id"] for meta, _ in scr}
            old = [json.loads(l) for l in open(out_path, encoding="utf-8")]
            kept = [c for c in old if c["screen"] not in done_here] + kept
        with open(out_path, "w", encoding="utf-8") as f:
            for c in kept:
                f.write(json.dumps(c, ensure_ascii=False) + "\n")
        total["kept"] += len(kept)
        print(f"[{code}] {len(kept)} commands on {len({c['screen'] for c in kept})} screens "
              f"({sum(c['split'] == 'heldout' for c in kept)} held out) in {time.time() - t0:.0f} s -> {os.path.relpath(out_path, ROOT)}")
    try:
        with open(USAGE_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": round(time.time(), 3), "what": "training.generate", "model": a.model, "cloud": True,
                                "calls": total["calls"], "cost_usd": round(total["cost"], 4)}) + "\n")
    except OSError:
        pass
    print(f"calls {total['calls']} | cost ${total['cost']:.3f} | kept {total['kept']} | dropped {total['dropped']} {total['why']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
