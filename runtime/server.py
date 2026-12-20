from __future__ import annotations

import os
import sys
import threading
from collections.abc import Callable, Iterable, Sequence
from typing import IO

from . import version, vendors, wire
from .command_queue import Command, CommandQueue, signal_stop
from .historyclear import handle_history_clear
from .service import HIDDEN_TEXT, mask_transcript
from .state_events import StateEvents
from .typed_command import COMMAND_BUSY_MESSAGE as COMMAND_BUSY_MESSAGE
from .typed_command import TypedCommandCallbacks, TypedCommandRunner
from .wire_confirm import WireConfirmer

CORE_VERSION = version.CORE_VERSION


def reserve_stdout() -> IO[str]:
    """Hold the real standard output for records and point descriptor 1 at standard error.

    A library that prints (a progress bar, a warning) would otherwise put a byte in the record
    stream. Called before anything that might print is imported.
    """
    duplicate = os.dup(1)
    os.dup2(2, 1)
    return os.fdopen(duplicate, "w", encoding="utf-8", newline="\n")


class OverlayBridge:
    """The Overlay interface over wire records; what the core draws over the screen goes to the client.

    `state`, `transcript`, `answer` and `confirm` are the service's own event stream and the
    confirmer's, so they are not repeated here; only the drawing primitives are overlay records.
    """

    def __init__(self, send: Callable[[object], bool | None]) -> None:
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
                             browser_commands=preferences.browser_commands(),
                             mode=preferences.mode(), speak_replies=preferences.speak_replies(),
                             conversation=preferences.conversation(), look_always=preferences.look_always(),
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
        for name in preferences.PREFERENCE_FIELDS:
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
                 detect_language: Callable[[str], str] | None = None, confirm_timeout: float | None = None,
                 presence: Callable[[], tuple[bool, str | None]] | None = None,
                 secure_input: Callable[[], bool] | None = None,
                 store_key: Callable[[str, str], bool] | None = None,
                 model_ids: Callable[[str], tuple[str, ...]] | None = None,
                 accounts_source: Callable[[], wire.Accounts] | None = None):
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
        self._store_key = store_key
        self._model_ids = model_ids
        self._accounts_source = accounts_source
        self._send_lock = threading.Lock()
        self._confirmer = (None if confirm_timeout is None else
                           WireConfirmer(self._send, confirm_timeout, is_stopped=self._is_stopped))
        self._overlay = OverlayBridge(self._send)
        self._service = None
        self._service_lock = threading.Lock()
        self._built = False
        self._warned = 0
        self._quit = False
        self._state_events = StateEvents()
        self._say_jobs = CommandQueue()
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
        elif isinstance(record, wire.KeySet):
            vendors.store_key(record, self._send, self._store_key, self._refresh_accounts)
        elif isinstance(record, wire.ModelsList):
            vendors.list_models(record, self._send, self._model_ids)
        elif isinstance(record, wire.PrivacyAdd):
            self._change_privacy(record.kind, record.value, add=True)
        elif isinstance(record, wire.PrivacyRemove):
            self._change_privacy(record.kind, record.value, add=False)
        elif isinstance(record, wire.HistoryClear):
            self._clear_history()
        elif isinstance(record, wire.ProfileReload):
            from . import me
            me.reload()
        elif isinstance(record, wire.ConfirmReply) and self._confirmer is not None:
            self._confirmer.deliver(record.id, record.accept)
        elif isinstance(record, wire.PermissionsCheck):
            self._permissions_check()
        elif isinstance(record, wire.Quit):
            self._cancel()
            self._state_events.suppress()
            self._send(wire.Bye())

    def _start(self) -> None:
        self._ensure_service()
        if not self._built:
            self._state_events.emit_transition("loading", self._state, self._send)
        ticket = self._state_events.begin_resume()
        try:
            self._service.start()
        except BaseException:
            self._state_events.restore_suppression(ticket)
            raise
        self._built = True
        self._flush_warnings()

    def _stop(self) -> None:
        self._cancel()
        self._state_events.suppress()
        if self._service is not None:
            self._service.stop()
        self._state_events.emit_transition("stopped", self._state, self._send)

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

    def _clear_history(self) -> None:
        """Clear history while holding the live session through the acknowledgment."""
        live = getattr(self._service, "live", None)
        is_busy = self._say_jobs.is_busy() or (self._service is not None and live is None)
        handle_history_clear(live, self._send, is_busy=is_busy)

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
        self._say_jobs.cancel()
        signal_stop(self._service)
        if self._confirmer is not None:
            self._confirmer.cancel_pending()

    def _is_stopped(self) -> bool:
        """Whether the current service's stop flag is set; a service without one is not stopped."""
        stop_flag = getattr(self._service, "stop_flag", None)
        if stop_flag is None:
            return False

        return bool(stop_flag.is_set())

    def _say(self, record: wire.Say) -> None:
        """Queue a typed request; a hidden transcript is not a command that can be repeated."""
        if HIDDEN_TEXT in record.text:
            return
        detector = self._detect_language if self._detect_language is not None else _detect_language
        self._say_jobs.put(record.text, record.lang or detector(record.text))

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
            builder = self._accounts_source if self._accounts_source is not None else vendors.accounts
            self._accounts = builder()
        return self._accounts

    def _refresh_accounts(self) -> wire.Accounts:
        self._accounts = None
        return self._accounts_now()

    def _ensure_service(self) -> None:
        with self._service_lock:
            if self._service is not None or self._say_jobs.is_closed():
                return

            service = self._service_factory(
                lang=self._settings.read().language, brain=None,
                on_event=self._on_event, confirm=self._confirmer or "direct", overlay=self._overlay)
            if not self._say_jobs.is_closed():
                self._service = service
                return

        signal_stop(service)
        try:
            service.close()
        except Exception as error:  # noqa: BLE001  the core is exiting: a service that will not close must not stop it
            self._log(f"closing the service failed: {_error_category(error)}")

    def _work(self) -> None:
        self._say_jobs.work(
            self._run_command,
            lambda error: self._send(wire.Error(_error_category(error), False)))

    def _run_command(self, text: str, lang: str, generation: int | None = None) -> None:
        generation = self._say_jobs.generation() if generation is None else generation
        if HIDDEN_TEXT in text:
            return
        if not self._say_jobs.run_when_current(generation, self._ensure_service):
            signal_stop(self._service)
            return
        if not self._say_jobs.run_when_current(generation, self._service.build):
            return
        self._built = True
        self._flush_warnings()
        if not self._say_jobs.run_when_current(generation, lambda: self._resume_state_events(generation)):
            return
        callbacks = TypedCommandCallbacks(self._send, self._send_final_transcript, self._log)
        runner = TypedCommandRunner(self._say_jobs, self._service.live, callbacks)
        runner.run(Command(text, lang, generation), getattr(self._service, "stop_flag", None))

    def _send_final_transcript(self, report, text: str, lang: str) -> None:
        final = self._final_transcript(report, text)
        if not final:
            return
        language = _text(getattr(report, "lang", "")) or lang
        hidden = mask_transcript(final, language, is_secure_input=self._is_secure_input_active())
        if hidden:
            self._send(wire.Transcript(hidden, language, True))

    def _resume_state_events(self, generation: int) -> bool:
        """Let service state events through only while the typed command is current."""
        return self._state_events.resume_when(lambda: self._say_jobs.is_current(generation))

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
            self._state_events.emit_service(data["value"], self._state, self._send)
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
        self._state_events.suppress()
        self._cancel()
        self._say_jobs.close()
        self._worker.join(2.0)
        if not self._service_lock.acquire(blocking=False):
            return

        service = self._service
        self._service_lock.release()
        if service is None:
            return

        try:
            service.close()
        except Exception as error:  # noqa: BLE001  the core is exiting: a service that will not close must not stop it
            self._log(f"closing the service failed: {_error_category(error)}")

    def _send(self, record: object, is_allowed: Callable[[], bool] | None = None) -> bool:
        """Write one record; False when it cannot be encoded, is stale or the stream is closed."""
        try:
            text = wire.encode(record)
        except wire.WireError as error:
            category = _error_category(error)
            self._log(f"skipping a record that cannot be encoded: {category}")
            self._send(wire.Error(category, False))
            return False

        try:
            with self._send_lock:
                if self._quit or (is_allowed is not None and not is_allowed()):
                    return False

                if isinstance(record, wire.Bye):
                    self._quit = True

                self._writer.write(text + "\n")
                self._writer.flush()
        except (BrokenPipeError, ValueError, OSError) as error:
            self._log(f"the record stream is closed: {_error_category(error)}")
            self._quit = True
            return False

        return True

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
