from __future__ import annotations

import os
import queue
import secrets
import sys
import threading
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import IO

from . import version, wire
from .safety import Confirmer, Risk
from .service import HIDDEN_TEXT, mask_transcript

CORE_VERSION = version.CORE_VERSION


def reserve_stdout() -> IO[str]:
    """Hold the real standard output for records and point descriptor 1 at standard error.

    A library that prints (a progress bar, a warning) would otherwise put a byte in the record
    stream. Called before anything that might print is imported.
    """
    duplicate = os.dup(1)
    os.dup2(2, 1)
    return os.fdopen(duplicate, "w", encoding="utf-8", newline="\n")


@dataclass
class _Question:
    answered: threading.Event
    accepted: bool = False
    cancelled: bool = False


class WireConfirmer(Confirmer):
    """Carries the safety question to the client and the answer back, on the same gateway."""

    def __init__(self, send: Callable[[object], None], timeout: float = 30.0) -> None:
        self._send = send
        self.timeout = timeout
        self._lock = threading.Lock()
        self._pending: dict[str, _Question] = {}

    def ask(self, question: str, risk: Risk, lang_code: str) -> bool:
        """Send a confirm_request and wait for its confirm_reply, then always send confirm_closed."""
        from .describe import confirmation_detail
        question_id = f"c-{secrets.token_hex(4)}"
        pending = _Question(threading.Event())
        with self._lock:
            self._pending[question_id] = pending
        self._send(wire.ConfirmRequest(question_id, question, risk.kind, self.timeout,
                                       confirmation_detail(risk, lang_code)))
        replied = pending.answered.wait(self.timeout)
        with self._lock:
            self._pending.pop(question_id, None)
        self._send(wire.ConfirmClosed(question_id, _close_reason(replied, pending)))
        return replied and not pending.cancelled and pending.accepted

    def deliver(self, question_id: str, accepted: bool) -> None:
        """The person's answer; a reply for an id nobody is waiting on is dropped."""
        with self._lock:
            pending = self._pending.get(question_id)
        if pending is not None:
            pending.accepted = accepted
            pending.answered.set()

    def cancel_pending(self) -> None:
        """Every question still up is a no (the client left, or a stop arrived)."""
        with self._lock:
            pending = list(self._pending.values())
        for question in pending:
            question.cancelled = True
            question.answered.set()


def _close_reason(replied: bool, pending: _Question) -> str:
    if pending.cancelled:
        return "cancelled"
    return "answered" if replied else "timeout"


class OverlayBridge:
    """The Overlay interface over wire records; what the core draws over the screen goes to the client.

    `state`, `transcript`, `answer` and `confirm` are the service's own event stream and the
    confirmer's, so they are not repeated here; only the drawing primitives are overlay records.
    """

    def __init__(self, send: Callable[[object], None]) -> None:
        self._send = send

    def start(self) -> bool:
        return True

    def state(self, value: str) -> None:
        pass

    def transcript(self, text: str, lang: str = "") -> None:
        pass

    def ring(self, frame: Sequence[float], label: str = "", ms: int = 1200) -> None:
        try:
            self._send(wire.Overlay("ring", frame=tuple(float(x) for x in frame), label=label, ms=float(ms)))
        except (TypeError, ValueError):
            return None

    def draw(self, shape: str, frame: Sequence[float], text: str = "", ms: float | None = None) -> None:
        try:
            self._send(wire.Overlay("draw", shape=shape, frame=tuple(float(x) for x in frame), label=text,
                                    ms=None if ms is None else float(ms)))
        except (TypeError, ValueError):
            return None

    def note(self, text: str, frame: Sequence[float] | None = None, ms: float | None = None) -> None:
        try:
            self._send(wire.Overlay("note", text=text,
                                    frame=None if frame is None else tuple(float(x) for x in frame),
                                    ms=None if ms is None else float(ms)))
        except (TypeError, ValueError):
            return None

    def erase(self) -> None:
        self.clear()

    def clear(self) -> None:
        self._send(wire.Overlay("clear"))

    def confirm(self, question: str, seconds: float) -> None:
        pass

    def answer(self, text: str, seconds: float = 8.0) -> None:
        pass

    def stop(self) -> None:
        pass


class SettingsStore:
    """The settings the menu bar keeps, read and written through the same stores it uses."""

    def __init__(self) -> None:
        from . import preferences
        preferences.load()

    def read(self) -> wire.Settings:
        """The current settings: activation and hold key from runtime.activation, the cloud choice
        and the account from runtime.cloud, the rest from runtime.preferences."""
        from . import activation, cloud, preferences
        from .fast import config
        saved = activation.load_settings()
        background_default = bool((config().get("background") or {}).get("enabled", False))
        look_default = bool((config().get("look") or {}).get("enabled", False))
        current = preferences.current()
        return wire.Settings(language=current.language, activation=saved.mode, hold_key=saved.hold_key,
                             cloud="auto" if cloud.allowed() and cloud.planner_name() != "none" else "off",
                             account=cloud.planner_name(),
                             background=preferences.background_enabled(background_default),
                             show_targets=preferences.show_targets(True),
                             look=preferences.look(look_default),
                             private_apps=current.private_apps, private_sites=current.private_sites)

    def apply(self, changes: wire.Changes) -> wire.Settings:
        """Store what a well-formed value names; an unknown language or key is left as it was."""
        from . import activation, cloud
        saved = activation.load_settings()
        saved_changed = False
        language = _valid_language(changes.language)
        if changes.activation is not None:
            saved.mode = changes.activation
            saved_changed = True
        if changes.hold_key is not None and changes.hold_key in activation.key_names():
            saved.hold_key = changes.hold_key
            saved_changed = True
        if saved_changed:
            activation.save_settings(saved)
        if changes.account is not None:
            enabled: bool | None = None
            if changes.cloud is not None:
                enabled = changes.cloud == "auto"
            elif changes.account == "none":
                enabled = False
            cloud.choose_account(changes.account, enabled=enabled)
        elif changes.cloud is not None:
            cloud.choose(changes.cloud == "auto")
        self._save_preferences(changes, language)
        return self.read()

    def add_private(self, kind: str, value: str) -> wire.Settings:
        """Add one app or site to the never-to-the-cloud list; ValueError when it is neither."""
        from . import preferences
        preferences.add_private(kind, value)
        return self.read()

    def remove_private(self, kind: str, value: str) -> wire.Settings:
        """Drop one app or site from the never-to-the-cloud list."""
        from . import preferences
        preferences.remove_private(kind, value)
        return self.read()

    @staticmethod
    def _save_preferences(changes: wire.Changes, language: str | None) -> None:
        from dataclasses import replace
        from . import preferences
        current = preferences.current()
        updated = current
        for name in ("background", "show_targets", "look"):
            value = getattr(changes, name)
            if value is not None:
                updated = replace(updated, **{name: value})
        if language is not None:
            updated = replace(updated, language=language)
        if updated != current:
            preferences.save(updated)


class Server:
    """Reads client records from `reader` and writes core records to `writer`, until input ends."""

    def __init__(self, service_factory: Callable[..., object], reader: Iterable[str], writer: IO[str], *,
                 error_writer: IO[str] | None = None, core_version: str = CORE_VERSION,
                 languages: Sequence[str] | None = None, accounts: wire.Accounts | None = None,
                 settings: object | None = None, permissions: object | None = None,
                 detect_language: Callable[[str], str] | None = None, confirm_timeout: float = 30.0,
                 presence: Callable[[], tuple[bool, str | None]] | None = None,
                 secure_input: Callable[[], bool] | None = None):
        self._service_factory = service_factory
        self._reader = reader
        self._writer = writer
        self._error_writer = error_writer if error_writer is not None else sys.stderr
        self._core_version = core_version
        self._languages = languages
        self._accounts = accounts
        self._settings = settings if settings is not None else SettingsStore()
        self._permissions = permissions
        self._detect_language = detect_language
        self._presence = presence
        self._secure_input = secure_input
        self._send_lock = threading.Lock()
        self._confirmer = WireConfirmer(self._send, confirm_timeout)
        self._overlay = OverlayBridge(self._send)
        self._service = None
        self._built = False
        self._warned = 0
        self._quit = False
        self._say_jobs: queue.Queue = queue.Queue()
        self._worker = threading.Thread(target=self._work, name="freefall-say", daemon=True)

    def serve(self) -> int:
        """Read records until the input ends or `quit` arrives; always close the service."""
        self._worker.start()
        try:
            for line in self._reader:
                self._handle(line)
                if self._quit:
                    break
        finally:
            self._shutdown()
        return 0

    def _handle(self, line: str) -> None:
        try:
            record = wire.decode(line)
        except wire.WireError as error:
            self._log(f"skipping a line that cannot be decoded: {_error_category(error)}")
            return
        if record is None:
            return
        try:
            self._dispatch(record)
        except Exception as error:  # noqa: BLE001  a handler that fails is reported, never fatal here
            self._send(wire.Error(_error_category(error), False))

    def _dispatch(self, record: object) -> None:
        if isinstance(record, wire.Hello):
            self._send(wire.Ready(self._core_version, self._settings.read(),
                                  self._languages_now(), self._accounts_now()))
        elif isinstance(record, wire.Start):
            self._start()
        elif isinstance(record, wire.Stop):
            self._stop()
        elif isinstance(record, wire.Cancel):
            self._cancel()
        elif isinstance(record, wire.Say):
            self._say(record)
        elif isinstance(record, wire.SettingsSet):
            connection = getattr(self._service, "connection", None)
            changing = record.changes.cloud is not None or record.changes.account is not None
            if connection and changing:
                with connection.lock:
                    connection.invalidate()
                    settings = self._settings.apply(record.changes)
            else:
                settings = self._settings.apply(record.changes)
            self._send(wire.SettingsChanged(settings))
        elif isinstance(record, wire.PrivacyAdd):
            self._change_privacy(record.kind, record.value, add=True)
        elif isinstance(record, wire.PrivacyRemove):
            self._change_privacy(record.kind, record.value, add=False)
        elif isinstance(record, wire.HistoryClear):
            self._send(wire.HistoryCleared(self._clear_history()))
        elif isinstance(record, wire.ProfileReload):
            from . import me
            me.reload()
        elif isinstance(record, wire.ConfirmReply):
            self._confirmer.deliver(record.id, record.accept)
        elif isinstance(record, wire.PermissionsCheck):
            self._permissions_check()
        elif isinstance(record, wire.Quit):
            self._send(wire.Bye())
            self._quit = True

    def _start(self) -> None:
        self._ensure_service()
        if not self._built:
            self._send(self._state("loading"))
        self._service.start()
        self._built = True
        self._flush_warnings()

    def _stop(self) -> None:
        if self._service is not None:
            self._service.stop()
        self._send(self._state("stopped"))

    def _change_privacy(self, kind: str, value: str, add: bool) -> None:
        """Add or drop one app or site; a value that is neither is answered, never saved."""
        change = getattr(self._settings, "add_private" if add else "remove_private", None)
        if change is None:
            raise RuntimeError("these settings cannot keep a private list")
        try:
            settings = change(kind, value)
        except ValueError as error:
            self._send(wire.Error(str(error), False))
            return
        self._send(wire.SettingsChanged(settings))

    def _clear_history(self) -> int:
        """Forget what was learnt from past requests: plans, "again" and the decision log."""
        live = getattr(self._service, "live", None)
        clear = getattr(live, "clear_history", None)
        if clear is not None:
            return clear()
        from .history import clear_decisions
        from .plancache import PlanCache
        return PlanCache().clear() + clear_decisions()

    def _state(self, value: str) -> wire.State:
        """A state record, with whether the front place is private and where else work goes on."""
        private, app = self._presence_now()
        return wire.State(value, private=True if private else None,
                          background=wire.Background(app) if app else None)

    def _presence_now(self) -> tuple[bool, str | None]:
        if self._presence is not None:
            return self._presence()
        private = False
        live = getattr(self._service, "live", None)
        if live is not None and hasattr(live, "private_in_front"):
            try:
                private = bool(live.private_in_front())
            except Exception:  # noqa: BLE001  a state record is not worth failing over
                private = False
        try:
            from . import target
            app = target.current().name if target.is_in_background() else None
        except Exception:  # noqa: BLE001
            app = None
        return private, app

    def _cancel(self) -> None:
        self._confirmer.cancel_pending()
        self._stop_flag()

    def _stop_flag(self) -> None:
        flag = getattr(self._service, "stop_flag", None) if self._service is not None else None
        if flag is not None:
            flag.set()

    def _say(self, record: wire.Say) -> None:
        """Queue a typed request; a hidden transcript is not a command that can be repeated."""
        if HIDDEN_TEXT in record.text:
            return
        detector = self._detect_language if self._detect_language is not None else _detect_language
        self._say_jobs.put((record.text, record.lang or detector(record.text)))

    def _permissions_check(self) -> None:
        if self._permissions is not None:
            source = self._permissions
        else:
            from . import permissions as source
        state = source.status()
        self._send(wire.Permissions(
            accessibility=_permission_word(state.get("accessibility")),
            microphone=_permission_word(state.get("microphone")),
            screen_recording=_permission_word(state.get("screen_recording")),
            automation=_permission_word(state.get("input_monitoring"))))

    def _languages_now(self) -> tuple[str, ...]:
        if self._languages is None:
            self._languages = _languages()
        return tuple(self._languages)

    def _accounts_now(self) -> wire.Accounts:
        if self._accounts is None:
            self._accounts = _accounts()
        return self._accounts

    def _ensure_service(self) -> None:
        if self._service is None:
            self._service = self._service_factory(lang=self._settings.read().language, brain=None,
                                                  on_event=self._on_event, confirm=self._confirmer,
                                                  overlay=self._overlay)

    def _work(self) -> None:
        while True:
            job = self._say_jobs.get()
            if job is None:
                return
            try:
                self._run_command(*job)
            except Exception as error:  # noqa: BLE001  a request that fails is reported, never fatal
                self._send(wire.Error(_error_category(error), False))

    def _run_command(self, text: str, lang: str) -> None:
        if HIDDEN_TEXT in text:
            return
        self._ensure_service()
        self._service.build()
        self._built = True
        self._flush_warnings()
        live = self._service.live
        live.deliberate = True
        self._service.stop_flag.clear()
        live.start()
        live.last_site = None
        live.speech_started()
        self._send_final_transcript(live.finish(text, lang), text, lang)

    def _send_final_transcript(self, report, text: str, lang: str) -> None:
        final = self._final_transcript(report, text)
        if not final:
            return
        language = _text(getattr(report, "lang", "")) or lang
        hidden = mask_transcript(final, language, is_secure_input=self._is_secure_input_active())
        if hidden:
            self._send(wire.Transcript(hidden, language, True))

    @staticmethod
    def _final_transcript(report, text: str) -> str:
        """Read the report transcript, hiding malformed or empty reports instead of raw text."""
        transcript = getattr(report, "transcript", None)
        if isinstance(transcript, str):
            if transcript:
                return transcript
            return HIDDEN_TEXT if _text(text) else ""
        return HIDDEN_TEXT

    def _is_secure_input_active(self) -> bool:
        """Ask the injected probe or the service; an unreadable probe hides the transcript."""
        checker = self._secure_input
        if checker is None:
            checker = getattr(self._service, "_secure", None)
        if not callable(checker):
            return False
        try:
            return bool(checker())
        except Exception:  # noqa: BLE001  fail closed: unmasked speech never reaches a listener
            return True

    def _on_event(self, kind: str, data: dict) -> None:
        if kind == "state" and data.get("value") in wire.STATES:
            self._send(self._state(data["value"]))
        elif kind == "transcript":
            self._send(wire.Transcript(_text(data.get("text")), _text(data.get("lang")), False))
        elif kind == "action":
            self._send(wire.Action(_text(data.get("line")), _text(data.get("status")),
                                   description=_optional_text(data.get("description")),
                                   app=_optional_text(data.get("app")),
                                   step=_optional_int(data.get("step")), of=_optional_int(data.get("of")),
                                   count=_optional_int(data.get("count"))))
        elif kind == "answer":
            self._send(wire.Answer(_text(data.get("text")), _text(data.get("lang"))))
        elif kind == "level" and _is_number(data.get("value")):
            self._send(wire.Level(min(1.0, max(0.0, float(data["value"])))))
        elif kind == "looked":
            self._send(wire.Looked(_text(data.get("app")), data.get("surface") is True))
        elif kind == "download" and isinstance(data.get("done"), int) and isinstance(data.get("total"), int):
            self._send(wire.Download(_text(data.get("name")), data["done"], data["total"]))
        elif kind == "report":
            self._send_final_transcript(data.get("report"), "", "")
        elif kind == "error":
            self._send(wire.Error(_text(data.get("message")), False))

    def _flush_warnings(self) -> None:
        warnings = list(getattr(self._service, "warnings", []))
        while self._warned < len(warnings):
            self._send(wire.Warning(warnings[self._warned]))
            self._warned += 1

    def _shutdown(self) -> None:
        self._confirmer.cancel_pending()
        self._stop_flag()
        if self._service is not None:
            try:
                self._service.close()
            except Exception as error:  # noqa: BLE001  the core is exiting: a service that will not close must not stop it
                self._log(f"closing the service failed: {_error_category(error)}")
        self._say_jobs.put(None)
        self._worker.join(2.0)

    def _send(self, record: object) -> None:
        text = wire.encode(record)
        try:
            with self._send_lock:
                self._writer.write(text + "\n")
                self._writer.flush()
        except (BrokenPipeError, ValueError, OSError) as error:
            self._log(f"the record stream is closed: {_error_category(error)}")
            self._quit = True

    def _log(self, message: str) -> None:
        try:
            print(message, file=self._error_writer, flush=True)
        except Exception:  # noqa: BLE001  a log that cannot be written must not stop the core
            pass


def _error_category(error: BaseException) -> str:
    """The exception class name, safe to report without its message."""
    return type(error).__name__


def _text(value) -> str:
    return value if isinstance(value, str) else ""


def _optional_text(value) -> str | None:
    return value if isinstance(value, str) and value else None


def _optional_int(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _permission_word(value) -> str:
    if value is True:
        return "granted"
    if value is False:
        return "denied"
    return "unknown"


def _valid_language(language: str | None) -> str | None:
    if language is None:
        return None
    from . import preferences
    return language if language == preferences.DEFAULT_LANGUAGE or language in _languages() else None


def _languages() -> tuple[str, ...]:
    from . import lang
    return tuple(lang.available())


def _accounts() -> wire.Accounts:
    from . import providers
    registry = providers.providers()
    usable = providers.usable({name: registry[name] for name in providers.AUTO_ORDER})
    return wire.Accounts(claude=usable["claude"], chatgpt=usable["chatgpt"], key=usable["key"])


def _detect_language(text: str) -> str:
    from transcription import langid
    return langid.detect(text)


def _new_service(**kwargs: object) -> object:
    from .service import Service
    return Service(**kwargs)


def main() -> int:
    """Run the core as the client's child: records on standard output, logs on standard error."""
    records = reserve_stdout()
    return Server(_new_service, sys.stdin, records).serve()


if __name__ == "__main__":
    raise SystemExit(main())
