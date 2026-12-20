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
listening | working | thinking | acting}), "transcript" ({"text", "lang"}), "action" ({"line",
"status"}), "answer" ({"text", "lang"}: what the agent tells the user, shown on the overlay),
"report" ({"report": LiveReport}) and "error" ({"message"}).

It owns the pieces that make the agent safe to leave running: the double-Escape stop, the
watcher that stops it when the user touches the mouse or the keyboard, local risk checks,
and the overlay that shows what it hears and what it is about to touch.
"""
from __future__ import annotations

import re
import threading
import time
from typing import TYPE_CHECKING

from . import environment
from .audio import MicrophoneUnavailable
from .listener_health import (
    ACTIVATION_ERROR_MESSAGE, MICROPHONE_ERROR_MESSAGE, ActivationUnavailable,
    activation_lost, refuse_activation, refuse_microphone, stop_activation)
from .model_lifecycle import ModelLifecycle, ReleasableModel
from .model_loading import _load_models_together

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


class Service:
    _guards: GuardSet | None = None   # the stop taps, shared by every instance in this process
    _guard_lock = threading.Lock()

    def __init__(self, lang: str = "auto", brain: str | None = None, on_event=None, stt: str | None = None,
                 dry_run: bool = False, confirm: str | Confirmer = "direct", overlay: bool | Overlay = True,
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
        self._idle_release = None          # runtime.mem.IdleRelease, created by build()
        self._model_lifecycle = ModelLifecycle(self._releasable_models)
        self._last_warm = 0.0              # monotonic time of the last planner connection warm-up
        self._warm_lock = threading.Lock()
        self.overlay = None
        self.default_lang = "es"
        self.connection = None
        self.live = None
        self.lessons = None                # runtime.lessonsstore.LessonStore, or None: where a failure's lesson is kept
        self.warnings: list[str] = []
        self.capture = None                # runtime.captureprobe.Watch: the capture self-test, when looking is on

    # ---------------------------------------------------------------- events
    def _emit(self, kind: str, data: dict) -> None:
        if self._closed:
            return                       # a retired generation must not wake the one that replaced it
        if self.capture is not None:
            self.capture.note(kind)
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
        from . import host

        try:
            return bool(host.current().guards.secure_input_active())
        except Exception:  # noqa: BLE001  fail closed: an unreadable host or probe means secure
            return True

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
            self._model_lifecycle.set_active(True)
            self._cancel_idle_release()
            if value == "listening":
                self._warm_models()
                self._warm_planner()
            return
        self._model_lifecycle.set_active(False)
        if self._idle_release is not None:
            self._idle_release.touch()

    def _cancel_idle_release(self) -> None:
        if self._idle_release is not None:
            self._idle_release.cancel()

    def _releasable_models(self) -> list[ReleasableModel]:
        """The always-loaded models that can be let go and brought back (release and ensure)."""
        brain = getattr(getattr(self, "live", None), "session", None)
        brain = getattr(brain, "brain", None)
        found = [getattr(self, "backend", None), brain, getattr(brain, "pre", None)]
        return [model for model in found if model is not None
                and hasattr(model, "release") and hasattr(model, "ensure")]

    def _release_idle_models(self) -> None:
        """Let the models go after a long silence. Never during a command, never after a close."""
        self._model_lifecycle.release()

    def _warm_models(self) -> None:
        """Load what the coming command needs, off the listener's thread, while the user speaks."""
        self._model_lifecycle.warm()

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

    def _capture_warning(self, message: str) -> None:
        """Tell the client that the screen cannot really be captured."""
        self.warnings.append(message)
        self._emit("warning", {"message": message})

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
                from . import addressing, announcing, axtree, captureprobe, lang, mem
                from .background import PidBridge
                from .executor import Executor
                from .guide import gate
                from .live import LiveCommand
                from .safety import execution_policy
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
                executor = gate.wrap(Executor(self.reader, execution_policy(self.confirm), self.stop_flag,
                                              dry_run=self.dry_run, overlay=self.overlay, takeover=takeover))
                executor.pid_events = PidBridge()      # delivery inside the target process, live
                session = Session(self.brain, executor, self.reader, log=lambda *_: None)
                from .fast import Router
                from .memory import Memory
                self._check_open()
                from .intelligence.connection import configure
                from . import host
                from .deixis.ontop import OnTop
                from .pointer import PointerRecorder, SystemPointer
                self.live = LiveCommand(session, executor, router=Router(memory=Memory()), log=lambda *_: None, on_event=self._emit,
                                        trigger=self.trigger, announcer=announcing.build(),
                                        pointer=None if self.dry_run else PointerRecorder(SystemPointer()),
                                        on_top=None if self.dry_run else OnTop(host.current().screen))
                self._check_open()
                automatic = self.brain_name in (None, "auto") and not environment.variable("BRAIN")
                if not self.dry_run:
                    self.connection = configure(self.live, automatic and self._selector_is_trained(), self.warnings.append)
                    planner = getattr(getattr(self.live, "cloud", None), "brain", None)
                    self.live.addressing.set_judge(addressing.build(planner), addressing.limits())
                from transcription import second as second_hearing
                self.second = second_hearing.from_config(self.live.router.understood, language=self.lang)
                self.default_lang = lang.available()[0] if self.lang == "auto" else self.lang
                self._check_open()
                self._idle_release = mem.IdleRelease(self._release_idle_models, mem.idle_release_seconds())
                self._require_guards()
                self._built = True
            except BaseException:
                self._teardown()
                raise
            if not self.dry_run:
                self.capture = captureprobe.start_watch(self.reader, self.default_lang, self._capture_warning)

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
        from .realtime.build import conversation

        self.build()
        if self._halt.is_set() or self._closed:   # stopped while the models were loading: the microphone stays closed
            return
        if self._built and not once and source is None:
            runner = conversation(self)
            if runner is not None:
                runner.start()
                runner.wait()
                return

        activation = None
        try:
            activation = self._activation(live_mic=source is None)
            if self._halt.is_set():          # stopped while the activation watcher was starting
                return
            if activation_lost(activation):
                self._abort_active_command()
                raise self._refuse_activation()

            def is_stopped() -> bool:
                if self._halt.is_set() or not self._is_guarded():
                    return True
                if activation_lost(activation):
                    self._abort_active_command()
                    return True
                return False

            def chunks(src):
                try:
                    for chunk in src:
                        if is_stopped():
                            return
                        yield chunk
                except MicrophoneUnavailable:
                    self._abort_active_command()
                    raise

            self._emit("state", {"value": "idle"})
            try:
                source = source or self._microphone(activation)
                with source as src:
                    if self._halt.is_set():
                        return
                    if activation_lost(activation):
                        self._abort_active_command()
                        raise self._refuse_activation()
                    for rep in listen(chunks(src), self.backend, self.live, self.default_lang,
                                      once=once, activation=activation, second=getattr(self, "second", None),
                                      on_partial=lambda u: self._emit("transcript", {"text": u.text, "lang": u.lang}),
                                      should_stop=is_stopped):
                        self._emit("report", {"report": rep})
                        self._record_lesson(rep)
            except MicrophoneUnavailable as error:
                self._abort_active_command()
                if activation_lost(activation):
                    raise self._refuse_activation() from error
                raise self._refuse_microphone() from error
            if activation_lost(activation):
                self._abort_active_command()
                raise self._refuse_activation()
        finally:
            if activation is not None:
                stop_activation(activation)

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

    def _refuse_activation(self) -> ActivationUnavailable:
        self.warnings.append(ACTIVATION_ERROR_MESSAGE)
        self._emit("error", {"message": ACTIVATION_ERROR_MESSAGE})
        return refuse_activation()

    def _refuse_microphone(self) -> MicrophoneUnavailable:
        self.warnings.append(MICROPHONE_ERROR_MESSAGE)
        self._emit("error", {"message": MICROPHONE_ERROR_MESSAGE})
        return refuse_microphone()

    def _abort_active_command(self) -> None:
        live = getattr(self, "live", None)
        executor = getattr(live, "ex", None)
        stop = getattr(executor, "stop", None)
        if stop is not None:
            stop.set()
        flag = getattr(self, "stop_flag", None)
        if flag is not None and flag is not stop:
            flag.set()

    def _activation(self, live_mic: bool) -> Activation | None:
        """How the user says "this is for you": a held key, a wake phrase, or nothing at all
        (runtime/activation.py). A recording played from a file is always a command. A chosen
        activation that cannot start refuses to listen instead of falling back to the microphone."""
        if not live_mic:
            self._deliberate(True)
            return None
        from .activation import load_settings
        chosen = self.activation_settings or load_settings()
        try:
            act = self._new_activation(chosen)
        except Exception as error:
            raise self._refuse_activation() from error

        try:
            started = act.start()
        except Exception as error:
            stop_activation(act)
            raise self._refuse_activation() from error

        if not started or activation_lost(act):
            stop_activation(act)
            raise self._refuse_activation()

        self._deliberate(getattr(chosen, "mode", "hold") != "always")
        addressing = getattr(getattr(self, "live", None), "addressing", None)
        if addressing is not None:
            addressing.mode = chosen.mode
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
                except (ActivationUnavailable, MicrophoneUnavailable):
                    pass                     # the refusal already reached the user as actionable guidance
                except Exception as error:  # noqa: BLE001
                    self._emit("error", {"message": type(error).__name__})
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
        self._model_lifecycle.close()
        self.stop()
        self._teardown()

    @property
    def stopping(self) -> bool:
        """True while a listener that was told to stop is still finishing."""
        return self.running and self._halt.is_set()

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()
