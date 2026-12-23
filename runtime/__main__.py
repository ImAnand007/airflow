"""python -m runtime: talk to the Mac with the microphone, a typed command, a wav file or --doctor."""
from __future__ import annotations

import argparse
import os
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .live import LiveReport
    from .safety import StopFlag
    from .stop import GuardSet
    from .takeover import TakeoverWatcher

_URL_IN_TEXT = re.compile(r"https?://[^\s)\]}>\"']+")
_LOCAL_BRAINS = ("", "auto", "mlx")
_HIDDEN_TRANSCRIPT = "(transcript hidden)"
_DRY_RUN_BRAIN_ERROR = "dry run cannot use a remote brain; use the automatic local selector, mlx, or local on this Mac"


@dataclass(frozen=True)
class TextGuards:
    stop: StopFlag
    takeover: TakeoverWatcher | None


def _dry_run_brain_error(requested: str | None) -> str | None:
    from . import environment
    chosen = requested or environment.variable("BRAIN") or ""
    if chosen in _LOCAL_BRAINS:
        return None
    if chosen != "local":
        return _DRY_RUN_BRAIN_ERROR

    from .local_endpoint import is_trusted_local_endpoint
    from .planner import PROVIDERS
    endpoint = environment.variable("BASE_URL") or PROVIDERS["local"]["base_url"]
    return None if is_trusted_local_endpoint(endpoint) else _DRY_RUN_BRAIN_ERROR


def _display_text(value: object, *, is_misfire: bool = False) -> str:
    from .session import keep_words, redact_line
    text = str(value or "")
    if keep_words():
        return text
    if is_misfire and text.startswith("@brain"):
        return "@brain"

    return _URL_IN_TEXT.sub('"…"', redact_line(text))


def parse_arguments(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse the command line options."""
    parser = argparse.ArgumentParser(prog="python -m runtime", description=__doc__.split("\n")[0])
    parser.add_argument("--lang", default="auto", help="language code of a pack in data/lang, or auto")
    parser.add_argument("--text", help="run this typed command and exit")
    parser.add_argument("--audio", help="run the command spoken in this wav file and exit")
    parser.add_argument("--brain", default=None,
                        help="mlx (local selector, default), openrouter (cloud planner) or local (llama.cpp server)")
    parser.add_argument("--stt", default=None, help="multilingual (default) or per_language")
    parser.add_argument("--dry-run", action="store_true", help="plan and check, but do not act")
    parser.add_argument("--confirm", default="direct", choices=("direct", "dialog", "deny"),
                        help="run actions directly (default), ask first for risks, or deny them")
    parser.add_argument("--no-trigger", action="store_true", help="do not end commands early with the trigger")
    parser.add_argument("--no-overlay", action="store_true", help="do not show the on-screen layer")
    parser.add_argument("--activation", choices=["hold", "wake", "always"],
                        help="hold a key, start with a wake phrase, or always listen (default: saved, else hold)")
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
        if self.arguments.dry_run:
            refusal = _dry_run_brain_error(self.arguments.brain)
            if refusal is not None:
                print(refusal, file=sys.stderr)
                return 2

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
        from .safety import execution_policy

        return execution_policy(self.arguments.confirm)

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
        from .background import PidBridge
        from .executor import Executor
        from .guide import gate
        executor = gate.wrap(Executor(reader, confirmer, guards.stop, dry_run=self.arguments.dry_run,
                                      takeover=guards.takeover))
        executor.pid_events = PidBridge.for_executor(executor)  # delivery inside the target process, live
        return executor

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
            print(f"brain: {_display_text(error)}", file=sys.stderr)
            return 2
        try:
            guards = self._text_guards()
        except PermissionError as error:
            print(_display_text(error), file=sys.stderr)
            return 2

        confirmer = self._make_confirmer()
        executor = self._make_executor(reader, confirmer, guards)
        session = self._make_session(brain, executor, reader)
        trigger = None if arguments.no_trigger else self._make_trigger()
        live = self._make_live(session, executor, trigger)
        live.start()
        self._show_report(live.finish(arguments.text, language))
        return 0

    def _make_service(self, on_event: Callable[[str, dict[str, object]], None]) -> object:
        from .activation import load_settings
        from .service import Service
        arguments = self.arguments
        activation = load_settings() if arguments.activation or arguments.hold_key else None
        if activation is not None:
            activation.mode = arguments.activation or activation.mode
            activation.hold_key = arguments.hold_key or activation.hold_key
        return Service(lang=arguments.lang, brain=arguments.brain, on_event=on_event, stt=arguments.stt,
                       activation=activation, dry_run=arguments.dry_run, confirm=arguments.confirm,
                       overlay=not arguments.no_overlay, trigger=not arguments.no_trigger)

    def _run_service(self) -> int:
        arguments = self.arguments
        from .audio import FileSource, MicrophoneUnavailable
        emitted_errors: list[str] = []

        def on_event(kind: str, data: dict[str, object]) -> None:
            if kind == "transcript":
                print(f"\r  … {data['text']}", end="", flush=True)
            elif kind == "report":
                print("\r", end="")
                self._show_report(data["report"])
            elif kind == "answer":
                print(f"\n  » {data['text']}")
            elif kind == "error":
                shown = _display_text(data["message"])
                if shown and shown not in emitted_errors:
                    emitted_errors.append(shown)
                    print(f"\nerror: {shown}", file=sys.stderr)

        print("loading speech model ...", file=sys.stderr)
        service = self._make_service(on_event)
        try:
            service.build()
            for warning in service.warnings:
                print(f"warning: {_display_text(warning)}", file=sys.stderr)
            print("listening (double Escape stops a command, Ctrl+C quits)" if not arguments.audio
                  else f"playing {arguments.audio}", file=sys.stderr)
            service.run(FileSource(arguments.audio) if arguments.audio else None, once=bool(arguments.audio))
        except KeyboardInterrupt:
            pass
        except MicrophoneUnavailable:
            from .listener_health import MICROPHONE_ERROR_MESSAGE
            if MICROPHONE_ERROR_MESSAGE not in emitted_errors:
                print(MICROPHONE_ERROR_MESSAGE, file=sys.stderr)
            return 2
        except PermissionError as error:
            shown = _display_text(error)
            if shown not in emitted_errors:
                print(shown, file=sys.stderr)
            return 2
        finally:
            service.close()
        return 0

    def _show_report(self, report: LiveReport) -> None:
        first = f"{report.ms_first_action:.0f} ms" if report.ms_first_action is not None else "none"
        done = f"{report.ms_done:.0f} ms" if report.ms_done is not None else "-"
        from .session import keep_words
        transcript = report.transcript if keep_words() else _HIDDEN_TRANSCRIPT
        misfires = [_display_text(line, is_misfire=True) for line in report.misfires]
        error = _display_text(report.error)
        print(f"[{report.lang}] {transcript}\n  first action: {first} | done: {done} | "
              + ("no model" if not report.used_brain else f"brain calls {len(report.brain_calls)}")
              + (f" | cloud ${report.cost_usd:.5f}" if report.cloud_calls else "")
              + (f" | misfires {misfires}" if misfires else "")
              + (f" | error: {error}" if report.error else ""))

    def _doctor(self) -> int:
        from . import axtree, captureprobe, failuretrace, host, lang
        from .planner import PROVIDERS
        ok = True
        reader = axtree.make_reader()
        trusted = reader.trusted()
        permission = ("ok" if trusted else
                      "MISSING (System Settings > Privacy & Security > Accessibility)")
        print(f"accessibility permission : {permission}")
        ok &= trusted
        try:
            front = reader.front()
        except Exception:  # noqa: BLE001  a front that cannot be read is no window to capture
            front = None
        checked = captureprobe.probe(host.current().pixels, front)
        print(f"{'screen capture':<25}: {checked.result.value} ({checked.ms:.0f} ms)")
        if checked.result is captureprobe.Result.PERMISSION_DENIED:
            pane = host.current().permissions.settings_url("screen_recording")
            print(f"  grant Screen Recording in System Settings ({pane}); macOS ties the permission "
                  "to the app build, so a rebuilt app must be granted again")
        print(f"language packs           : {', '.join(lang.available())}")
        print(f"last failure             : {_display_text(failuretrace.last())}")
        for name, provider in PROVIDERS.items():
            if provider["key_env"]:
                have = bool(os.environ.get(provider["key_env"]))
                print(f"{provider['key_env']:25s}: {'set' if have else 'not set (needed for --brain ' + name + ')'}")
        try:
            import sounddevice as sd
            device = sd.query_devices(kind="input")
            print(f"microphone               : {device['name']}")
        except Exception as error:  # noqa: BLE001
            print(f"microphone               : MISSING ({type(error).__name__}: {_display_text(error)})")
            ok = False
        return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    """Run the command line entry point."""
    return CommandLine(argv).run()


if __name__ == "__main__":
    raise SystemExit(main())
