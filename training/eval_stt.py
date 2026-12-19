"""A speech backend on the recorded commands, the way the product listens to them.

    python -m training.eval_stt                                   # the configured backend, Spanish
    python -m training.eval_stt --factory transcription.parakeet:ParakeetRedecode --arg model=... --arg bits=8

Each recording of data/eval/<set>.<lang>.jsonl is fed to `backend.stream()` in the chunks the
microphone gives, and what is measured is what a user gets: the words of the final transcript
against the words that were said (word error rate, with the accents and the punctuation folded
away), how many commands the rules still read the same way they read what was said (`commands
heard`: runtime.fast.Router().parse gives the same intent, status and action line or recipe for
both), how long each update took to come, and how much memory the process holds at the end.
Nothing is executed and nothing leaves the machine. The recordings are never part of a training
set: they are one person's voice, kept to measure with.
"""
from __future__ import annotations

import argparse
import importlib
import json
import os
import re
import subprocess
import time
import wave

import numpy as np

from runtime.lang import ROOT, fold


def words(text: str) -> list[str]:
    return re.sub(r"[^a-z0-9ñ ]+", " ", fold(text)).split()


def edits(said: list[str], heard: list[str]) -> int:
    """Word-level edit distance."""
    row = list(range(len(heard) + 1))
    for i, a in enumerate(said, 1):
        previous, row[0] = row[0], i
        for j, b in enumerate(heard, 1):
            previous, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, previous + (a != b))
    return row[-1]


def reading(router, text: str, lang: str) -> list[tuple]:
    """How the rules read one sentence: (intent, status, action line or recipe) of every clause."""
    return [(step.intent, step.status, step.line or step.recipe) for step in router.parse(text, lang, final=True)]


def heard_same(router, said: str, transcript: str, lang: str) -> bool:
    """Whether the rules read what was heard the same way they read what was said."""
    return reading(router, said, lang) == reading(router, transcript, lang)


def footprint_mb() -> float | None:
    """Physical footprint of this process (macOS `footprint`); None where there is no such tool."""
    try:
        out = subprocess.run(["footprint", str(os.getpid())], capture_output=True, text=True).stdout
    except OSError:
        return None
    m = re.search(r"Footprint:\s*([\d.]+)\s*(KB|MB|GB)", out)
    return round(float(m.group(1)) * {"KB": 1 / 1024, "MB": 1, "GB": 1024}[m.group(2)]) if m else None


def load_audio(path: str) -> np.ndarray:
    with wave.open(path) as w:
        if w.getframerate() != 16000 or w.getnchannels() != 1:
            raise ValueError(f"{path}: 16 kHz mono expected")
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0


def make(a: argparse.Namespace):
    if not a.factory:
        import transcription
        return transcription.load(a.lang, a.backend)
    module, _, name = a.factory.partition(":")
    kwargs = {}
    for item in a.arg or ():
        key, _, value = item.partition("=")
        kwargs[key] = json.loads(value) if re.fullmatch(r"-?\d+(\.\d+)?|true|false|null|\[.*\]|\{.*\}", value) else value
    return getattr(importlib.import_module(module), name)(**kwargs)


def run(backend, commands: list[dict], audio_dir: str, chunk: int, lang: str = "es", router=None) -> dict:
    from runtime.fast import Router
    router = router or Router()
    wrong_words = said_words = wrong_sentences = commands_heard = 0
    update_ms: list[float] = []
    finish_ms: list[float] = []
    rows = []
    for c in commands:
        audio = load_audio(os.path.join(audio_dir, c["id"] + ".wav"))
        stream = backend.stream()
        partials = []
        for at in range(0, len(audio), chunk):
            t = time.perf_counter()
            for update in stream.feed(audio[at:at + chunk]):
                update_ms.append((time.perf_counter() - t) * 1e3)
                partials.append(update.text)
        t = time.perf_counter()
        final = stream.finish()
        finish_ms.append((time.perf_counter() - t) * 1e3)
        said, heard = words(c["text"]), words(final.text)
        n = edits(said, heard)
        wrong_words += n
        said_words += len(said)
        wrong_sentences += n > 0
        heard_ok = heard_same(router, c["text"], final.text, lang)
        commands_heard += heard_ok
        rows.append({"id": c["id"], "said": c["text"], "heard": final.text, "edits": n,
                     "heard_ok": heard_ok, "partials": partials})

    def pick(xs: list[float], q: float) -> float | None:
        return round(sorted(xs)[min(len(xs) - 1, int(len(xs) * q))], 1) if xs else None

    failed = [{"id": r["id"], "said": r["said"], "heard": r["heard"],
               "said_as": reading(router, r["said"], lang), "heard_as": reading(router, r["heard"], lang)}
              for r in rows if not r["heard_ok"]]
    return {"recordings": len(commands), "wer": round(wrong_words / max(1, said_words), 4), "wrong_words": wrong_words,
            "words": said_words, "sentences_with_an_error": wrong_sentences,
            "commands_heard": commands_heard, "heard_failed": failed,
            "update_ms": {"median": pick(update_ms, 0.5), "p90": pick(update_ms, 0.9), "n": len(update_ms)},
            "finish_ms": {"median": pick(finish_ms, 0.5), "p90": pick(finish_ms, 0.9)},
            "footprint_mb": footprint_mb(), "rows": rows}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m training.eval_stt")
    ap.add_argument("--set", default="live50")
    ap.add_argument("--lang", default="es")
    ap.add_argument("--backend", default=None, help="a backend of data/stt.yaml (default: the configured one)")
    ap.add_argument("--factory", default=None, help="module:callable that builds a Backend, instead of --backend")
    ap.add_argument("--arg", action="append", help="key=value for --factory; repeatable")
    ap.add_argument("--audio", default=os.path.join(ROOT, "data", "eval", "audio"), help="folder of <id>.wav recordings")
    ap.add_argument("--commands", default=None, help="the jsonl of what was said (default: data/eval/<set>.<lang>.jsonl)")
    ap.add_argument("--out", default=None, help="write every transcript and partial here, as JSON")
    ap.add_argument("--show", action="store_true", help="print the sentences that came out wrong")
    a = ap.parse_args(argv)
    listed = a.commands or os.path.join(ROOT, "data", "eval", f"{a.set}.{a.lang}.jsonl")
    with open(listed, encoding="utf-8") as f:
        commands = [json.loads(line) for line in f if line.strip()]
    commands = [c for c in commands if os.path.exists(os.path.join(a.audio, c["id"] + ".wav"))]
    if not commands:
        print(f"no recordings of {listed} in {a.audio}")
        return 1
    backend = make(a)
    from transcription import CHUNK
    result = run(backend, commands, a.audio, CHUNK, lang=a.lang)
    print(f"{getattr(backend, 'name', type(backend).__name__)}: {result['recordings']} recordings, "
          f"WER {100 * result['wer']:.1f}% ({result['wrong_words']}/{result['words']} words), "
          f"commands heard {result['commands_heard']}/{result['recordings']}, "
          f"sentences with an error {result['sentences_with_an_error']}/{result['recordings']}, "
          f"update median {result['update_ms']['median']} ms p90 {result['update_ms']['p90']} ms, "
          f"final {result['finish_ms']['median']} ms, footprint {result['footprint_mb']} MB")
    if a.show:
        for row in result["rows"]:
            if row["edits"]:
                print(f"   {row['id']}: {row['said']!r} -> {row['heard']!r}")
        for miss in result["heard_failed"]:
            print(f"   miss {miss['id']}: {miss['said']!r} -> {miss['heard']!r} "
                  f"({miss['said_as']} != {miss['heard_as']})")
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
