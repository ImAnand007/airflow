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
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .live import LiveReport
    from .safety import StopFlag
    from .stop import GuardSet
    from .takeover import TakeoverWatcher


@dataclass(frozen=True)
class TextGuards:
    stop: StopFlag
    takeover: TakeoverWatcher | None


def parse_arguments(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse the command line options."""
    parser = argparse.ArgumentParser(prog="python -m runtime", description=__doc__.split("\n")[0])
    parser.add_argument("--lang", default="auto", help="language code of a pack in data/lang, or auto")
    parser.add_argument("--text", help="run this typed command and exit")
    parser.add_argument("--audio", help="run the command spoken in this wav file and exit")
    parser.add_argument("--brain", default=None,
                        help="mlx (the local selector; default when it is installed), openrouter "
                             "(cloud planner) or local (a llama.cpp server)")
    parser.add_argument("--stt", default=None, help="multilingual (default) or per_language")
    parser.add_argument("--dry-run", action="store_true", help="plan and check, but do not act")
    parser.add_argument("--confirm", default="dialog", choices=("dialog", "deny"),
                        help="how final actions are confirmed: a dialog (default), or always refused")
    parser.add_argument("--no-trigger", action="store_true", help="do not end commands early with the trigger")
    parser.add_argument("--no-overlay", action="store_true", help="do not show the on-screen layer")
    parser.add_argument("--activation", choices=["hold", "wake", "always"],
                        help="how you tell the agent a sentence is for it: hold a key while speaking, "
                             "start with the wake phrase, or always listening (default: what was saved, else hold)")
    parser.add_argument("--hold-key",
                        help="the key to hold in hold mode (see data/activation.yaml; default right_option)")
    parser.add_argument("--doctor", action="store_true", help="check the setup and exit")
    return parser.parse_args(argv)


class CommandLine:
    def __init__(self, argv: list[str] | None = None) -> None:
        self.arguments = parse_arguments(argv)

    def run(self) -> int:
        """Run the selected command line mode."""
        if self.arguments.doctor:
            return self._doctor()

        self._load_preferences()
        if self.arguments.text:
            return self._run_text()

        return self._run_service()

    def _load_preferences(self) -> None:
        from . import preferences
        preferences.load()

    def _make_reader(self) -> object:
        from . import axtree
        return axtree.make_reader()

    def _make_brain(self) -> object:
        import action as selector
        return selector.make(self.arguments.brain)

    def _make_trigger(self) -> object:
        from action import trigger as trigger_model
        return trigger_model.load()

    def _make_confirmer(self) -> object:
        from .safety import DenyAll, DialogConfirmer
        return DialogConfirmer() if self.arguments.confirm == "dialog" else DenyAll()

    def _detect_language(self, text: str) -> str:
        from transcription import langid
        return langid.detect(text)

    def _install_guards(self) -> GuardSet:
        from .guards import install
        return install()

    def _require_guards(self, guards: GuardSet | None) -> GuardSet:
        from .guards import require_healthy
        return require_healthy(guards)

    def _make_executor(self, reader: object, confirmer: object, guards: TextGuards) -> object:
        from .executor import Executor
        return Executor(reader, confirmer, guards.stop, dry_run=self.arguments.dry_run,
                        takeover=guards.takeover)

    def _make_session(self, brain: object, executor: object, reader: object) -> object:
        from .session import Session
        return Session(brain, executor, reader)

    def _make_live(self, session: object, executor: object, trigger: object | None) -> object:
        from .live import LiveCommand
        return LiveCommand(session, executor, trigger=trigger)

    def _text_guards(self) -> TextGuards:
        if self.arguments.dry_run:
            from .safety import StopFlag
            return TextGuards(StopFlag(), None)

        guards = self._require_guards(self._install_guards())
        return TextGuards(guards.stop, guards.takeover)

    def _run_text(self) -> int:
        from .planner import BrainError

        arguments = self.arguments
        language = arguments.lang
        if language == "auto":
            language = self._detect_language(arguments.text)
        reader = self._make_reader()
        if not reader.trusted():
            reader.prompt_trust()
            print("Accessibility permission is missing for this terminal; grant it and run again.",
                  file=sys.stderr)
            return 2
        try:
            brain = self._make_brain()
        except BrainError as error:
            print(f"brain: {error}", file=sys.stderr)
            return 2
        try:
            guards = self._text_guards()
        except PermissionError as error:
            print(str(error), file=sys.stderr)
            return 2

        confirmer = self._make_confirmer()
        executor = self._make_executor(reader, confirmer, guards)
        session = self._make_session(brain, executor, reader)
        trigger = None if arguments.no_trigger else self._make_trigger()
        live = self._make_live(session, executor, trigger)
        live.start()
        self._show_report(live.finish(arguments.text, language))
        return 0

    def _run_service(self) -> int:
        arguments = self.arguments
        from .audio import FileSource
        from .service import Service

        def on_event(kind: str, data: dict[str, object]) -> None:
            if kind == "transcript":
                print(f"\r  … {data['text']}", end="", flush=True)
            elif kind == "report":
                print("\r", end="")
                self._show_report(data["report"])
            elif kind == "answer":
                print(f"\n  » {data['text']}")
            elif kind == "error":
                print(f"\nerror: {data['message']}", file=sys.stderr)

        print("loading speech model ...", file=sys.stderr)
        activation = None
        if arguments.activation or arguments.hold_key:
            from .activation import load_settings
            activation = load_settings()
            activation.mode = arguments.activation or activation.mode
            activation.hold_key = arguments.hold_key or activation.hold_key
        service = Service(lang=arguments.lang, brain=arguments.brain, on_event=on_event, stt=arguments.stt,
                          activation=activation, dry_run=arguments.dry_run, confirm=arguments.confirm,
                          overlay=not arguments.no_overlay, trigger=not arguments.no_trigger)
        try:
            service.build()
            for warning in service.warnings:
                print(f"warning: {warning}", file=sys.stderr)
            print("listening (double Escape stops a command, Ctrl+C quits)" if not arguments.audio
                  else f"playing {arguments.audio}", file=sys.stderr)
            service.run(FileSource(arguments.audio) if arguments.audio else None, once=bool(arguments.audio))
        except KeyboardInterrupt:
            pass
        except PermissionError as error:
            print(str(error), file=sys.stderr)
            return 2
        finally:
            service.close()
        return 0

    def _show_report(self, report: LiveReport) -> None:
        first = f"{report.ms_first_action:.0f} ms" if report.ms_first_action is not None else "none"
        done = f"{report.ms_done:.0f} ms" if report.ms_done is not None else "-"
        print(f"[{report.lang}] {report.transcript}\n  first action: {first} | done: {done} | "
              + ("no model" if not report.used_brain else f"brain calls {len(report.brain_calls)}")
              + (f" | cloud ${report.cost_usd:.5f}" if report.cloud_calls else "")
              + (f" | misfires {report.misfires}" if report.misfires else "")
              + (f" | error: {report.error}" if report.error else ""))

    def _doctor(self) -> int:
        from . import axtree, lang
        from .planner import PROVIDERS
        ok = True
        reader = axtree.make_reader()
        trusted = reader.trusted()
        permission = ("ok" if trusted else
                      "MISSING (System Settings > Privacy & Security > Accessibility)")
        print(f"accessibility permission : {permission}")
        ok &= trusted
        print(f"language packs           : {', '.join(lang.available())}")
        for name, provider in PROVIDERS.items():
            if provider["key_env"]:
                have = bool(os.environ.get(provider["key_env"]))
                print(f"{provider['key_env']:25s}: {'set' if have else 'not set (needed for --brain ' + name + ')'}")
        try:
            import sounddevice as sd
            device = sd.query_devices(kind="input")
            print(f"microphone               : {device['name']}")
        except Exception as error:  # noqa: BLE001
            print(f"microphone               : MISSING ({type(error).__name__}: {error})")
            ok = False
        return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    """Run the command line entry point."""
    return CommandLine(argv).run()


if __name__ == "__main__":
    raise SystemExit(main())
