"""Record the evaluation commands with your own voice.

    python -m benchmark.record --lang es            # then --lang en
    python -m benchmark.record --lang es --set live50 --redo

For each command it shows the text; press Enter, say it, press Enter again. The recording is
saved as data/eval/audio/<id>.wav (16 kHz mono), which the benchmark uses instead of the
synthetic voice. Type s + Enter to skip a command, r + Enter after one to record it again,
q + Enter to stop. Recordings stay on this Mac (they are git-ignored).
"""
from __future__ import annotations

import argparse
import os
import queue

import numpy as np

from benchmark.run import EVAL, load_set

SR = 16000


def record_until_enter() -> np.ndarray:
    import sounddevice as sd
    q: queue.Queue = queue.Queue()
    with sd.InputStream(samplerate=SR, channels=1, dtype="float32", callback=lambda d, f, t, s: q.put(d[:, 0].copy())):
        input("   ● grabando... Enter para terminar ")
    parts = []
    while not q.empty():
        parts.append(q.get())
    return np.concatenate(parts) if parts else np.zeros(0, dtype=np.float32)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m benchmark.record")
    ap.add_argument("--lang", required=True)
    ap.add_argument("--set", default="live50")
    ap.add_argument("--redo", action="store_true", help="record again the commands that already have audio")
    a = ap.parse_args(argv)
    import soundfile as sf
    out = os.path.join(EVAL, "audio")
    os.makedirs(out, exist_ok=True)
    cmds = load_set(a.set, a.lang)
    todo = [c for c in cmds if a.redo or not os.path.exists(os.path.join(out, c["id"] + ".wav"))]
    print(f"{len(todo)} comandos por grabar de {len(cmds)} ({a.set}, {a.lang}). Hablá natural, como le hablarías a la compu.\n")
    for i, c in enumerate(todo, 1):
        path = os.path.join(out, c["id"] + ".wav")
        while True:
            print(f"[{i}/{len(todo)}]  «{c['text']}»")
            k = input("   Enter para grabar (s = saltar, q = salir) ").strip().lower()
            if k == "q":
                return 0
            if k == "s":
                break
            x = record_until_enter()
            if len(x) < SR * 0.3:
                print("   muy corto, de nuevo")
                continue
            sf.write(path, x, SR)
            if input(f"   guardado ({len(x) / SR:.1f} s). Enter = siguiente, r = repetir ").strip().lower() != "r":
                break
    print("listo: los audios están en data/eval/audio/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
