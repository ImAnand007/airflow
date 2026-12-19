"""A second hearing on the recorded commands, the way the product gives a sentence's audio to a
model when the rules find no verb they know in what was heard.

    python -m training.eval_second --first data/eval/stt-live50-es.json

The first transcript of each recording is taken from the JSON `training.eval_stt --out` wrote
(so the same first model is measured once), or computed here with the configured backend. Every
recording the rules do not understand is then offered to each second hearing:

    today      the small model of each language (transcription/moonshine.py), then Whisper
    whisper    Whisper large-v3-turbo on MLX alone, as the second hearing
    cohere     Cohere Transcribe 2 Nano on MLX, one model for the whole sentence

What is reported per hearing: the sentences it recovers (a transcript the rules do understand),
the words still wrong of the transcript the product would end up using, how many of the
recordings the rules understand in the end, and how long each hearing took. Nothing is executed
and nothing leaves the machine; the recordings are one person's voice, kept to measure with.
"""
from __future__ import annotations

import argparse
import json
import os

import numpy as np

from runtime.lang import ROOT
from transcription.base import CHUNK

from .eval_stt import edits, load_audio, words

COHERE_MODEL = "CohereLabs/cohere-transcribe-2.0-nano"


def understood_with(router, text: str, code: str) -> bool:
    """Whether the rules recognise a command in what was heard, as the product asks."""
    clause = router.clauses(text, router.language(text, code))[:1]
    return any(kind != "none" for kind, _, _, _, _ in clause)


def chunks_of(audio: np.ndarray) -> list:
    return [audio[at:at + CHUNK] for at in range(0, len(audio), CHUNK)]


def hearing(name: str, understood):
    from transcription import second, whisper
    if name == "today":
        return second.SecondOpinion(understood, last=whisper.transcribe)
    if name == "whisper":
        return second.SecondOpinion(understood, whole=whisper.transcribe)
    if name == "cohere":
        from transcription.cohere import whole_sentence
        return second.SecondOpinion(understood, whole=whole_sentence(COHERE_MODEL))
    raise ValueError(f"unknown second hearing {name!r}")


def measure(name: str, commands: list[dict], audio_dir: str, first_texts: dict) -> dict:
    import time

    from runtime.fast import Router
    router = Router()
    understood = lambda text, code: understood_with(router, text, code)
    opinion = hearing(name, understood)
    tried = recovered = understood_end = 0
    wrong_words = said_words = 0
    times = []
    rows = []
    for command in commands:
        audio = load_audio(os.path.join(audio_dir, command["id"] + ".wav"))
        first = first_texts.get(command["id"], "")
        final = first
        if first and not understood(first, command["_lang"]):
            tried += 1
            t = time.perf_counter()
            better = opinion.better(chunks_of(audio), first, command["_lang"])
            times.append((time.perf_counter() - t) * 1e3)
            if better:
                recovered += 1
                final = better[0]
        if final and understood(final, command["_lang"]):
            understood_end += 1
        said, heard = words(command["text"]), words(final)
        wrong_words += edits(said, heard)
        said_words += len(said)
        rows.append({"id": command["id"], "first": first, "final": final})
    return {"hearing": name, "recordings": len(commands), "tried": tried, "recovered": recovered,
            "understood": understood_end, "wer": round(wrong_words / max(1, said_words), 4),
            "wrong_words": wrong_words, "words": said_words,
            "ms_median": round(float(np.median(times)), 1) if times else None,
            "ms_total": round(float(sum(times)), 1) if times else None, "rows": rows}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m training.eval_second")
    ap.add_argument("--set", default="live50")
    ap.add_argument("--lang", default="es")
    ap.add_argument("--first", default=None, help="the JSON training.eval_stt --out wrote (its rows: id -> heard)")
    ap.add_argument("--audio", default=os.path.join(ROOT, "data", "eval", "audio"))
    ap.add_argument("--hearing", action="append", help="today, whisper or cohere; repeatable (default: all)")
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)

    listed = os.path.join(ROOT, "data", "eval", f"{a.set}.{a.lang}.jsonl")
    with open(listed, encoding="utf-8") as handle:
        commands = [json.loads(line) for line in handle if line.strip()]
    commands = [c for c in commands if os.path.exists(os.path.join(a.audio, c["id"] + ".wav"))]
    for command in commands:
        command["_lang"] = a.lang
    if not commands:
        print(f"no recordings of {listed} in {a.audio}")
        return 1

    first_texts = {}
    if a.first:
        with open(a.first, encoding="utf-8") as handle:
            first_texts = {row["id"]: row["heard"] for row in json.load(handle)["rows"]}
    else:
        import transcription
        backend = transcription.load(a.lang, None)
        for command in commands:
            stream = backend.stream()
            audio = load_audio(os.path.join(a.audio, command["id"] + ".wav"))
            for update in stream.feed(audio):
                pass
            first_texts[command["id"]] = stream.finish().text

    results = [measure(name, commands, a.audio, first_texts)
               for name in (a.hearing or ["today", "whisper", "cohere"])]
    for result in results:
        print(f"{result['hearing']:8s}: tried {result['tried']:2d}, recovered {result['recovered']:2d}, "
              f"understood {result['understood']:2d}/{result['recordings']}, "
              f"WER {100 * result['wer']:.1f}% ({result['wrong_words']}/{result['words']} words), "
              f"hearing median {result['ms_median']} ms, total {result['ms_total']} ms")
    if a.out:
        with open(a.out, "w", encoding="utf-8") as handle:
            json.dump(results, handle, ensure_ascii=False, indent=1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
