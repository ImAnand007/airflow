"""python -m runtime: talk to the Mac.

    python -m runtime                         # microphone, language detected per utterance
    python -m runtime --lang es               # fixed language
    python -m runtime --text "open notes"     # skip speech: run one typed command
    python -m runtime --audio command.wav     # a recorded command instead of the microphone
    python -m runtime --dry-run ...           # show what it would do; act on nothing
    python -m runtime --brain local           # a local llama.cpp server instead of OpenRouter
    python -m runtime --doctor                # check permissions, keys and models

Double Escape stops the current command at once.
"""
from __future__ import annotations

import argparse
import os
import sys
import time


def doctor() -> int:
    from . import axtree, lang
    from .planner import PROVIDERS
    ok = True
    r = axtree.make_reader()
    trusted = r.trusted()
    print(f"accessibility permission : {'ok' if trusted else 'MISSING (System Settings > Privacy & Security > Accessibility)'}")
    ok &= trusted
    print(f"language packs           : {', '.join(lang.available())}")
    for name, p in PROVIDERS.items():
        if p["key_env"]:
            have = bool(os.environ.get(p["key_env"]))
            print(f"{p['key_env']:25s}: {'set' if have else 'not set (needed for --brain ' + name + ')'}")
    try:
        import sounddevice as sd
        d = sd.query_devices(kind="input")
        print(f"microphone               : {d['name']}")
    except Exception as e:  # noqa: BLE001
        print(f"microphone               : MISSING ({type(e).__name__}: {e})")
        ok = False
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m runtime", description=__doc__.split("\n")[0])
    ap.add_argument("--lang", default="auto", help="language code of a pack in data/lang, or auto")
    ap.add_argument("--text", help="run this typed command and exit")
    ap.add_argument("--audio", help="run the command spoken in this wav file and exit")
    ap.add_argument("--brain", default=None, help="mlx (the local selector; default when it is installed), openrouter (cloud planner) or local (a llama.cpp server)")
    ap.add_argument("--stt", default=None, help="multilingual (default) or per_language")
    ap.add_argument("--dry-run", action="store_true", help="plan and check, but do not act")
    ap.add_argument("--confirm", default="dialog", choices=("dialog", "deny"),
                    help="how final actions are confirmed: a dialog (default), or always refused")
    ap.add_argument("--no-trigger", action="store_true", help="do not end commands early with the trigger")
    ap.add_argument("--no-overlay", action="store_true", help="do not show the on-screen layer")
    ap.add_argument("--activation", choices=["hold", "wake", "always"],
                    help="how you tell the agent a sentence is for it: hold a key while speaking, start with the wake "
                         "phrase, or always listening (default: what was saved, else hold)")
    ap.add_argument("--hold-key", help="the key to hold in hold mode (see data/activation.yaml; default right_option)")
    ap.add_argument("--doctor", action="store_true", help="check the setup and exit")
    a = ap.parse_args(argv)
    if a.doctor:
        return doctor()

    from . import axtree, lang
    from . import preferences
    from .executor import Executor
    from .planner import BrainError, ChatBrain
    from .safety import DenyAll, DialogConfirmer, StopFlag
    from .session import Session
    from .stop import EscapeWatcher

    preferences.load()
    reader = axtree.make_reader()
    if not reader.trusted():
        reader.prompt_trust()
        print("Accessibility permission is missing for this terminal; grant it and run again.", file=sys.stderr)
        return 2
    try:
        import action as selector
        from action import trigger as _trigger
        brain = selector.make(a.brain)
    except BrainError as e:
        print(f"brain: {e}", file=sys.stderr)
        return 2
    stop = StopFlag()
    watcher = EscapeWatcher(stop, on_stop=lambda: print("\n[stopped: double Escape]"))
    if not watcher.start():
        print("warning: the double-Escape stop key could not be installed (Input Monitoring permission?)", file=sys.stderr)
    session = Session(brain, Executor(reader, DialogConfirmer() if a.confirm == "dialog" else DenyAll(), stop, dry_run=a.dry_run), reader)

    from .live import LiveCommand, listen
    live = LiveCommand(session, session.ex, trigger=_trigger.load() if not a.no_trigger else None)

    def show(rep):
        first = f"{rep.ms_first_action:.0f} ms" if rep.ms_first_action is not None else "none"
        done = f"{rep.ms_done:.0f} ms" if rep.ms_done is not None else "-"
        print(f"[{rep.lang}] {rep.transcript}\n  first action: {first} | done: {done} | "
              + ("no model" if not rep.used_brain else f"brain calls {len(rep.brain_calls)}")
              + (f" | cloud ${rep.cost_usd:.5f}" if rep.cloud_calls else "")
              + (f" | misfires {rep.misfires}" if rep.misfires else "") + (f" | error: {rep.error}" if rep.error else ""))

    if a.text:
        code = a.lang
        if code == "auto":
            from transcription import langid
            code = langid.detect(a.text)
        stop.clear()
        live.start()
        show(live.finish(a.text, code))
        return 0

    # Speech: the same service the menu bar app runs, with its events printed.
    from .audio import FileSource
    from .service import Service

    def on_event(kind, data):
        if kind == "transcript":
            print(f"\r  … {data['text']}", end="", flush=True)
        elif kind == "report":
            print("\r", end="")
            show(data["report"])
        elif kind == "answer":
            print(f"\n  » {data['text']}")
        elif kind == "error":
            print(f"\nerror: {data['message']}", file=sys.stderr)

    print("loading speech model ...", file=sys.stderr)
    activation = None
    if a.activation or a.hold_key:
        from .activation import load_settings
        activation = load_settings()
        activation.mode = a.activation or activation.mode
        activation.hold_key = a.hold_key or activation.hold_key
    service = Service(lang=a.lang, brain=a.brain, on_event=on_event, stt=a.stt, activation=activation,
                      dry_run=a.dry_run, confirm=a.confirm, overlay=not a.no_overlay, trigger=not a.no_trigger)
    try:
        service.build()
        for w in service.warnings:
            print(f"warning: {w}", file=sys.stderr)
        print("listening (double Escape stops a command, Ctrl+C quits)" if not a.audio else f"playing {a.audio}", file=sys.stderr)
        service.run(FileSource(a.audio) if a.audio else None, once=bool(a.audio))
    except KeyboardInterrupt:
        pass
    except PermissionError as e:
        print(str(e), file=sys.stderr)
        return 2
    finally:
        service.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
