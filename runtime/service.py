"""The whole agent as one object: listen, understand, act. The command line and the menu bar
app both run this.

    service = Service(lang="auto", brain="mlx", on_event=print)
    service.start()            # a background thread; returns at once
    ...
    service.stop()

`brain`: "auto" (the default: rules, then the local selector; automatic cloud escalation only
with explicit FREEFALL_CLOUD=1 and a configured key, and only when the local selector is installed),
"mlx" (nothing leaves the Mac) or "openrouter" (the cloud planner for everything the rules do
not resolve, an explicit opt-in).

`on_event(kind, data)` is called from the service's thread: "state" ({"value": idle |
listening | thinking | acting}), "transcript" ({"text", "lang"}), "action" ({"line",
"status"}), "answer" ({"text", "lang"}: what the agent tells the user, shown on the overlay),
"report" ({"report": LiveReport}) and "error" ({"message"}).

It owns the pieces that make the agent safe to leave running: the double-Escape stop, the
watcher that stops it when the user touches the mouse or the keyboard, the confirmation gate,
and the overlay that shows what it hears and what it is about to touch.
"""
from __future__ import annotations

import re
import threading
import time
from typing import TYPE_CHECKING, Callable

from . import environment

if TYPE_CHECKING:
    from desktop.overlay.client import Overlay

    from .activation import Activation, Settings
    from .lessons import FailureReport
    from .lessonsstore import LessonStore
    from .safety import Confirmer, StopFlag
    from .stop import GuardSet
    from .takeover import TakeoverWatcher

PLANNER_WARM_INTERVAL_IN_SECONDS = 5.0    # at most one connection warm-up to the planner this often
HIDDEN_TEXT = "•••"
_SECRET_PLACEHOLDER = re.compile(r"\{secret\.\d+\}")
ACTIVATION_ERROR_MESSAGE = (
    "the key to talk could not be watched. Allow Freefall in "
    "System Settings > Privacy & Security > Input Monitoring, then start again"
)


class ActivationUnavailable(PermissionError):
    pass


def mask_transcript(text: str, lang: str, is_secure_input: bool) -> str:
    """Hide spoken secrets and secret placeholders; hide everything while a secure field has input.

    Args:
        text: Words to show for one transcript.
        lang: Language code used to find the words that introduce a secret.
        is_secure_input: Whether secure event input is active.

    Returns:
        The text safe to show, or the hidden placeholder when masking fails.
    """
    if not text:
        return text
    if is_secure_input:
        return HIDDEN_TEXT
    try:
        from . import me
        shown, _said = me.mask_secrets(text, lang)
        return _SECRET_PLACEHOLDER.sub(HIDDEN_TEXT, shown)
    except Exception:  # noqa: BLE001  fail closed: unmasked speech never reaches a listener
        return HIDDEN_TEXT


def _load_in_parallel(loaders: list[tuple[str, Callable[[], object]]]) -> dict[str, object]:
    """Run every loader at the same time and return what each one produced, by name.

    Each loader runs on its own thread and every thread is joined before this returns, so a loader
    that fails never leaves another one running. The first failure is raised once all have ended.

    Args:
        loaders: the name and callable of each model to load.

    Returns:
        Each loader's result, keyed by its name.

    Raises:
        BaseException: the first error a loader raised, after every loader has ended.
    """
    results: dict[str, object] = {}
    errors: dict[str, BaseException] = {}

    def run(name: str, loader: Callable[[], object]) -> None:
        try:
            results[name] = loader()
        except BaseException as error:  # noqa: BLE001  kept here, raised once every thread has ended
            errors[name] = error

    threads = [threading.Thread(target=run, args=(name, loader), name=f"freefall-load-{name}", daemon=True)
               for name, loader in loaders]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    for name, _loader in loaders:
        if name in errors:
            raise errors[name]

    return results


def _load_models_together(loaders: list[tuple[str, Callable[[], object]]],
                          concurrent: bool | None = None) -> dict[str, object]:
    """Load every model at the same time, or one after another when this Mac cannot hold them all
    at once (runtime/capacity.py, runtime/mem.py).

    Args:
        loaders: the name and callable of each model to load.
        concurrent: load them together; None asks runtime/mem.py.

    Returns:
        Each loader's result, keyed by its name.
    """
    if concurrent is None:
        from . import mem
        concurrent = mem.concurrent_loads_allowed()
    if concurrent:
        return _load_in_parallel(loaders)
    return {name: loader() for name, loader in loaders}


class Service:
    _guards: GuardSet | None = None   # the stop taps, shared by every instance in this process
    _guard_lock = threading.Lock()

    def __init__(self, lang: str = "auto", brain: str | None = None, on_event=None, stt: str | None = None,
                 dry_run: bool = False, confirm: str | Confirmer = "dialog", overlay: bool | Overlay = True,
                 trigger: bool = True, activation=None):
        self.activation_settings = activation     # runtime.activation.Settings; None: what the user saved
        self.lang, self.brain_name, self.on_event, self.stt = lang, brain, on_event, stt
        self.dry_run, self.confirm, self.use_overlay, self.use_trigger = dry_run, confirm, overlay, trigger
        self._thread: threading.Thread | None = None
        self._halt = threading.Event()
        self._closed = False
        self._lock = threading.RLock()
        self._building = threading.Lock()
        self._built = False
        self._command_active = False       # a command is being heard or carried out: nothing is let go
        self._idle_release = None          # runtime.mem.IdleRelease, created by build()
        self._last_warm = 0.0              # monotonic time of the last planner connection warm-up
        self._warm_lock = threading.Lock()
        self.overlay = None
        self.default_lang = "es"
        self.connection = None
        self.live = None
        self.lessons = None                # runtime.lessonsstore.LessonStore, or None: where a failure's lesson is kept
        self.warnings: list[str] = []

    # ---------------------------------------------------------------- events
    def _emit(self, kind: str, data: dict) -> None:
        if self._closed:
            return                       # a retired generation must not wake the one that replaced it
        if kind == "transcript" and data.get("text"):
            if self._is_secure_input():
                # A password field has the keyboard: whatever is being said is not put on the screen.
                data = {**data, "text": HIDDEN_TEXT}
            else:
                # Nor is a password that is being said: what is shown while speaking has it hidden too.
                data = self._masked_transcript(data)
        if kind == "state":
            self._on_state(data.get("value", "idle"))
        if kind == "answer" and data.get("text"):
            # What the agent has to tell the user: shown on the overlay.
            if self.overlay is not None:
                self.overlay.answer(data["text"])
        if self.overlay is not None:
            if kind == "state":
                self.overlay.state(data.get("value", "idle"))
            elif kind == "transcript":
                self.overlay.transcript(data.get("text", ""), data.get("lang", ""))
        if self.on_event is not None:
            try:
                self.on_event(kind, data)
            except Exception:  # noqa: BLE001  a listener that fails must not stop the agent
                pass

    @staticmethod
    def _masked_transcript(data: dict) -> dict:
        """Hide spoken secrets and placeholders; fail closed when masking fails."""
        shown = mask_transcript(data["text"], data.get("lang") or "", is_secure_input=False)
        return {**data, "text": shown}

    def _is_secure_input(self) -> bool:
        """Whether a secure field has the keyboard; an unreadable probe hides the transcript."""
        try:
            return bool(self._secure())
        except Exception:  # noqa: BLE001  fail closed: unmasked speech never reaches a listener
            return True

    @staticmethod
    def _secure() -> bool:
        from . import secure
        return bool(secure.secure_input_active())

    def _lesson_store(self) -> LessonStore:
        """A fresh store for this Mac's lessons; `data/lessons.yaml` is read here and may be bad."""
        from . import lessonsstore
        return lessonsstore.LessonStore()

    def _record_lesson(self, report: FailureReport) -> None:
        """Keep a lesson from a failed command, only while the user has lessons on and the command
        did not happen where what the user sees or types must stay on the Mac.

        Only the failure code, the language and the date are ever kept (runtime/lessons.py).
        """
        from . import lessons
        if not lessons.enabled():
            self.lessons = None          # a consent that is gone also drops the store it built
            return

        if self._private_context(report) or self._is_secure_input():
            return

        failure = lessons.failure_of(report)
        if failure is None:
            return

        try:
            store = self.lessons
            if store is None or store.is_changed_on_disk():
                store = self._lesson_store()
                self.lessons = store
            store.record(failure)
        except (OSError, ValueError):  # a store that cannot be trusted is dropped, never logged
            self.lessons = None

    @staticmethod
    def _private_context(report: FailureReport) -> bool:
        """Whether a failure happened where a lesson must not be kept.

        A report that does not carry the decision is an unknown context and counts as private.
        """
        return getattr(report, "private", None) is not False

    # ---------------------------------------------------------------- idle models
    def _on_state(self, value: str) -> None:
        """The command lifecycle drives the idle timer: the always-loaded models are let go only
        after a long silence, never while a command is being heard or carried out."""
        if value in ("listening", "thinking", "acting"):
            self._command_active = True
            self._cancel_idle_release()
            if value == "listening":
                self._warm_models()
                self._warm_planner()
            return
        self._command_active = False
        if self._idle_release is not None:
            self._idle_release.touch()

    def _cancel_idle_release(self) -> None:
        if self._idle_release is not None:
            self._idle_release.cancel()

    def _releasable_models(self) -> list:
        """The always-loaded models that can be let go and brought back (release and ensure)."""
        brain = getattr(getattr(self, "live", None), "session", None)
        brain = getattr(brain, "brain", None)
        found = [getattr(self, "backend", None), brain, getattr(brain, "pre", None)]
        return [model for model in found if model is not None
                and hasattr(model, "release") and hasattr(model, "ensure")]

    def _release_idle_models(self) -> None:
        """Let the models go after a long silence. Never during a command, never after a close."""
        if self._closed or self._command_active:
            return
        for model in self._releasable_models():
            try:
                model.release()
            except Exception:  # noqa: BLE001  freeing memory must never stop the service
                pass

    def _warm_models(self) -> None:
        """Load what the coming command needs, off the listener's thread, while the user speaks."""
        models = self._releasable_models()

        def ensure_all() -> None:
            for model in models:
                try:
                    model.ensure()
                except Exception:  # noqa: BLE001  a model that will not load is reported when it is used
                    pass

        threading.Thread(target=ensure_all, name="freefall-warm", daemon=True).start()

    def _warm_planner(self) -> None:
        """Open the cloud planner's connection while the user speaks, so the first request that
        reaches it does not pay for DNS, TCP and TLS. Off the listener's thread, at most once
        every few seconds. No cloud planner is nothing to do."""
        cloud = getattr(getattr(self, "live", None), "cloud", None)
        brain = getattr(cloud, "brain", None)
        if brain is None or not hasattr(brain, "warm"):
            return
        now = time.monotonic()
        with self._warm_lock:
            if now - self._last_warm < PLANNER_WARM_INTERVAL_IN_SECONDS:
                return
            self._last_warm = now
        threading.Thread(target=brain.warm, name="freefall-warm-planner", daemon=True).start()

    # ---------------------------------------------------------------- assembly
    def _load_selector(self) -> object:
        import action as selector
        return selector.make(self.brain_name, self._selector_is_trained)

    def _load_trigger(self) -> object:
        if not self.use_trigger:
            return None
        from action import trigger as trigger_model
        return trigger_model.load()

    def _load_speech(self) -> object:
        import transcription as stt
        return stt.load(self.lang, self.stt)

    def _selector_is_trained(self) -> bool:
        import action as selector
        return selector.trained()

    def _require_selector(self) -> None:
        """Fail before starting any loader when the local selector is required and missing."""
        import action as selector
        selector.require_selector(self.brain_name, self._selector_is_trained)

    def _load_models(self) -> None:
        """Load the local selector, the trigger and the speech model. A required selector that is
        missing fails before any loader starts. Otherwise the models load at the same time when
        this Mac can hold them all at once, one after another when it cannot (runtime/capacity.py,
        runtime/mem.py). They do not depend on each other. Any loader that fails fails the build,
        after every other loader has been joined, so no thread is left behind. The
        untrained-selector warning stays with the load it belongs to.
        """
        self._require_selector()
        loaded = _load_models_together([
            ("selector", self._load_selector),
            ("trigger", self._load_trigger),
            ("speech", self._load_speech),
        ])
        self.brain = loaded["selector"]
        self.trigger = loaded["trigger"]
        self.backend = loaded["speech"]
        if not getattr(self.brain, "cloud", False) and not self._selector_is_trained():
            self.warnings.append("the trained selector is not installed (models/selector): "
                                 "the untrained base model is in use")

    def _install_guards(self) -> tuple[StopFlag, TakeoverWatcher | None]:
        """Share one verified guard set across all acting services."""
        if self.dry_run:
            from .safety import StopFlag
            return StopFlag(), None

        from .guards import require_healthy

        with Service._guard_lock:
            if Service._guards is None:
                Service._guards = self._new_guards()
            guards = Service._guards

        self.warnings.extend(guards.warnings)
        require_healthy(guards)
        return guards.stop, guards.takeover

    def _is_guarded(self) -> bool:
        guards = Service._guards
        return self.dry_run or (guards is not None and guards.is_healthy)

    def _require_guards(self) -> None:
        if self.dry_run:
            return

        from .guards import require_healthy

        if require_healthy(Service._guards).stop is not self.stop_flag:
            raise PermissionError("the executor does not share the active guard stop flag")

    def _new_guards(self) -> GuardSet:
        from .guards import install

        return install()

    def build(self) -> None:
        """Load the models and wire the pieces. Slow (seconds) the first time; safe to call twice.
        A failure or a close during the slow parts unwinds what was already started."""
        with self._building:
            if self._built:
                self._require_guards()
                return
            with self._lock:
                if self._closed:
                    raise RuntimeError("the service is closed")
            try:
                from . import axtree, lang, mem
                from .executor import Executor
                from .live import LiveCommand
                from .safety import Confirmer, DenyAll, DialogConfirmer
                from .session import Session

                self.reader = axtree.make_reader()
                if not self.reader.trusted():
                    self.reader.prompt_trust()
                    raise PermissionError("Accessibility permission is missing for this app")
                self.stop_flag, takeover = self._install_guards()
                if self.use_overlay and not self.dry_run:
                    if isinstance(self.use_overlay, bool):
                        from desktop.overlay.client import Overlay
                        overlay = Overlay()
                        self.overlay = overlay if overlay.start() else None
                    else:
                        self.overlay = self.use_overlay
                    self._check_open()
                self._fetch_models()
                self._check_open()
                self._load_models()
                confirmer = self.confirm if isinstance(self.confirm, Confirmer) else \
                    (DialogConfirmer() if self.confirm == "dialog" else DenyAll())
                executor = Executor(self.reader, confirmer, self.stop_flag, dry_run=self.dry_run, overlay=self.overlay, takeover=takeover)
                session = Session(self.brain, executor, self.reader, log=lambda *_: None)
                from .fast import Router
                from .memory import Memory
                self._check_open()
                from .intelligence.connection import configure
                from . import host
                from .deixis.ontop import OnTop
                from .pointer import PointerRecorder, SystemPointer
                self.live = LiveCommand(session, executor, router=Router(memory=Memory()), log=lambda *_: None, on_event=self._emit,
                                        trigger=self.trigger,
                                        pointer=None if self.dry_run else PointerRecorder(SystemPointer()),
                                        on_top=None if self.dry_run else OnTop(host.current().screen))
                self._check_open()
                automatic = self.brain_name in (None, "auto") and not environment.variable("BRAIN")
                if not self.dry_run:
                    self.connection = configure(self.live, automatic and self._selector_is_trained(), self.warnings.append)
                from transcription import second as second_hearing
                router = self.live.router
                self.second = second_hearing.from_config(
                    lambda text, code: any(c[0] != "none" for c in router.clauses(text, router.language(text, code))[:1]))
                self.default_lang = lang.available()[0]
                self._check_open()
                self._idle_release = mem.IdleRelease(self._release_idle_models, mem.idle_release_seconds())
                self._require_guards()
                self._built = True
            except BaseException:
                self._teardown()
                raise

    def _fetch_models(self) -> None:
        """A light build carries a list of the project's own models instead of the models
        (runtime/models.py). What is missing is fetched before anything loads it, and the menu
        shows how far it is. With no address to fetch from, the start goes on as it always did."""
        from . import models
        try:
            if not models.missing() or not models.base_url():
                return
            shown = [-1]

            def show(done: int, total: int, name: str) -> None:
                percent = done * 100 // max(1, total)
                if percent != shown[0]:
                    shown[0] = percent
                    self._emit("download", {"done": done, "total": total, "name": name})

            models.ensure(on_progress=show, should_stop=lambda: self._closed)
        except models.ModelsError as e:
            self.warnings.append(f"the models could not be fetched ({e})")
        except Exception as e:  # noqa: BLE001  no network, a full disk: the start says so and goes on
            self.warnings.append(f"the models could not be fetched ({type(e).__name__}: {e})")
        finally:
            self._emit("download", {"done": 0, "total": 0})

    def _check_open(self) -> None:
        """A close that happened while the slow parts were loading stops the build before it starts
        more helpers the caller already gave up on."""
        with self._lock:
            if self._closed:
                raise RuntimeError("the service is closed")

    def _teardown(self) -> None:
        """Release every handle a build owns; safe to call twice and from the listener thread."""
        self._cancel_idle_release()
        with self._lock:
            live, self.live = self.live, None
            overlay, self.overlay = self.overlay, None
            self._built = False
        if live is not None and hasattr(live, "close"):
            try:
                live.close()
            except Exception:  # noqa: BLE001  teardown must release what it can
                pass
        if overlay is not None:
            try:
                overlay.stop()
            except Exception:  # noqa: BLE001
                pass

    # ---------------------------------------------------------------- running
    def _reset_stop(self) -> None:
        """A new listener generation starts with the stop flag clear; a stop that arrives after
        this point stays set until the listener has really ended."""
        self._halt.clear()
        flag = getattr(self, "stop_flag", None)
        if flag is not None:
            flag.clear()

    def run(self, source=None, once: bool = False) -> None:
        """Listen on `source` (the microphone by default) until `stop()`. Blocks; `start()` runs
        it on a thread."""
        with self._lock:
            if self._closed:
                raise RuntimeError("the service is closed")
            self._reset_stop()
        self._listen(source, once)

    def _listen(self, source, once) -> None:
        from .live import listen
        self.build()
        if self._halt.is_set() or self._closed:   # stopped while the models were loading: the microphone stays closed
            return
        activation = None
        try:
            activation = self._activation(live_mic=source is None)
            if self._halt.is_set():          # stopped while the activation watcher was starting
                return
            source = source or self._microphone(activation)

            def chunks(src):
                for chunk in src:
                    if self._halt.is_set() or not self._is_guarded():
                        return
                    yield chunk

            self._emit("state", {"value": "idle"})
            with source as src:
                if self._halt.is_set():
                    return
                for rep in listen(chunks(src), self.backend, self.live, self.default_lang, once=once, activation=activation,
                                  second=getattr(self, "second", None),
                                  on_partial=lambda u: self._emit("transcript", {"text": u.text, "lang": u.lang}),
                                  should_stop=lambda: self._halt.is_set() or not self._is_guarded()):
                    self._emit("report", {"report": rep})
                    self._record_lesson(rep)
        finally:
            if activation is not None:
                self._stop_activation(activation)

    @staticmethod
    def _microphone(activation):
        """The microphone: open only while the key is down when a held key says who is spoken to,
        open all the time when every sound has to be heard (always, or a wake phrase)."""
        if activation is not None and activation.mode == "hold":
            from .heldmic import HeldMic
            return HeldMic(activation)

        from .audio import Mic
        return Mic()

    def _new_activation(self, settings: Settings) -> Activation:
        from .activation import Activation
        return Activation(settings)

    @staticmethod
    def _stop_activation(activation: Activation) -> None:
        """Stop a partial or finished activation; a failing stop must not hide the activation result."""
        try:
            activation.stop()
        except Exception:  # noqa: BLE001  cleanup must not hide the activation failure
            pass

    def _refuse_activation(self) -> ActivationUnavailable:
        self.warnings.append(ACTIVATION_ERROR_MESSAGE)
        self._emit("error", {"message": ACTIVATION_ERROR_MESSAGE})
        return ActivationUnavailable(ACTIVATION_ERROR_MESSAGE)

    def _activation(self, live_mic: bool) -> Activation | None:
        """How the user says "this is for you": a held key, a wake phrase, or nothing at all
        (runtime/activation.py). A recording played from a file is always a command. A chosen
        activation that cannot start refuses to listen instead of falling back to the microphone."""
        if not live_mic:
            self._deliberate(True)
            return None
        from .activation import load_settings
        chosen = self.activation_settings or load_settings()
        act = self._new_activation(chosen)
        try:
            started = act.start()
        except Exception as error:
            self._stop_activation(act)
            raise self._refuse_activation() from error

        if not started:
            self._stop_activation(act)
            raise self._refuse_activation()

        self._deliberate(getattr(chosen, "mode", "hold") != "always")
        takeover = Service._guards.takeover if Service._guards else None
        if takeover is not None:
            takeover.ignore_keycodes = {act.keycode} if act.keycode is not None else set()
        return act

    def _deliberate(self, value: bool) -> None:
        """Tell the command runner whether what it hears was said to Freefall on purpose (a held key,
        the wake phrase, a recording) or may be anything said in the room (always listening):
        words the rules do not know are acted on only in the first case (runtime/live.py)."""
        if self.live is not None:
            self.live.deliberate = value

    def start(self) -> None:
        """Begin listening on a thread. Refused while a listener of this service is still alive
        (one that was told to stop and is finishing): two would act at once."""
        with self._lock:
            if self._closed:
                raise RuntimeError("the service is closed")
            thread = self._thread
            if thread is not None and thread.is_alive():
                if not self._halt.is_set():
                    return                   # already listening
                raise RuntimeError("the previous listener has not stopped yet")
            self._thread = None
            self._reset_stop()               # cleared before thread creation only: a later stop holds

            def target():
                try:
                    self._listen(None, False)
                except Exception as e:  # noqa: BLE001
                    self._emit("error", {"message": type(e).__name__})
                finally:
                    if self._closed:
                        self._teardown()
                    self._emit("state", {"value": "stopped"})

            self._thread = threading.Thread(target=target, name="freefall-service", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        """Stop acting now and stop listening. The thread is kept until it has really ended, so
        `running`, `stopping` and `start()` tell the truth."""
        self._halt.set()
        if getattr(self, "stop_flag", None) is not None:
            self.stop_flag.set()
        with self._lock:
            thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=3.0)
            with self._lock:
                if self._thread is thread and not thread.is_alive():
                    self._thread = None

    def close(self) -> None:
        """Stop, and give back what the service holds: the action thread and the overlay. A close
        during loading is completed by the listener thread as soon as the build returns."""
        with self._lock:
            self._closed = True
        self.stop()
        self._teardown()

    @property
    def stopping(self) -> bool:
        """True while a listener that was told to stop is still finishing."""
        return self.running and self._halt.is_set()

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()
