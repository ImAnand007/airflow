"""One spoken command, handled while it is being spoken.

    live = LiveCommand(session, executor)
    live.start()
    live.update(text, lang, quiet_ms)        # every partial transcript: fires what the rules resolve
    report = live.finish(text, lang, t_end)  # end of speech: the rest, then the brain if needed

Actions run on a worker thread, in order, so listening never waits for an app to open. Each
clause is acted on once. When the final transcript no longer leads to an action that already
ran, that is a misfire: the corrected clause runs if nothing was built on the wrong one, and
otherwise the rest of the command is not run (it would act on the wrong screen).

A clause that needs the screen waits for what came before it: the queued actions, the app
in front, the page the command navigated to. When one of those did not happen the command
stops there and says why, rather than act on whatever is in front.

`listen` drives this from an audio source and a speech backend.
"""
from __future__ import annotations

import functools
import inspect
import queue
import re
import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import CancelledError, Future
from contextlib import nullcontext
from dataclasses import dataclass, field
from typing import NamedTuple

from .actions import VERBS, Action, parse_line
from .activity import Activity, Page
from .answerrequest import AnswerRequest
from .axtree import Snapshot
from .binding import Binding
from .deixis.act import carry_out
from .deixis.pointing import Pointing
from .draft import Drafter, key as draft_key, same_but_the_verb
from .describe import line_description
from .executor import DONE, FAILED, NOOP, PLAYER_WANTS, REFUSED, Result
from .fast import BRAIN, READY, Router, Step, config, player_key, site_fact
from .hush import StopListener
from .lang import fold
from .measurement import Measurement
from .measurement.local import SpeechTiming
from .phase import LongPhase
from .picturebudget import MOST_PICTURES, PictureBudget
from .picturescreen import PictureScreen
from .ready import has_content
from .repetition import HALTED, TOLD_TO_STOP, Repetition, pacing_from, repeat_until_told, summary_status
from .revision import DRAFT_CLAUSE, STALE_READ, SUPERSEDED, Revision, Ticket
from .routing import Target
from .sightclaim import Ahead, SightClaim
from . import localdraft, look, marks, me, negation, proper, surface, surfacewords
from . import screenwords
from . import target as command_target


class _ActionResult(NamedTuple):
    """One action's outcome, written by the worker and read by finish()."""
    line: str
    status: str
    detail: str
    risk: str | None
    t0: float
    t1: float

_WORDS = re.compile(r"\w+")
_PLAYER_SIZE_LINES = ("key player.fullscreen", "key player.windowed")
_PLAYER_TRANSITION_SECONDS = 2.0
_PRE_SIGHT_DRAFT_WAIT_IN_SECONDS = 0.5
_SEEN_AHEAD_WAIT_IN_SECONDS = 0.3


@dataclass
class LiveReport:
    lang: str = ""
    transcript: str = ""
    actions: list = field(default_factory=list)      # [{"line", "status", "detail", "source", "t"}], t in ms from the end of speech
    ms_first_action: float | None = None             # negative: it started before the speaker finished
    ms_done: float | None = None                     # end of speech -> last action finished
    fast_actions: int = 0
    misfires: list = field(default_factory=list)
    brain_calls: list = field(default_factory=list)
    used_brain: bool = False
    local_drafted: bool = False        # its first action was decided while the user spoke
    cloud_calls: int = 0
    cost_usd: float = 0.0
    error: str = ""
    answer: str = ""                                  # what the agent tells the user (the result of a question or a task)
    finished: bool = False
    refused: bool = False                             # the user answered no: the request ended there
    private: bool = True


@dataclass
class _Job:
    """One action submitted to the worker, with the future its command waits on."""
    line: str
    lang: str
    results: list[_ActionResult]
    future: Future
    ticket: Ticket | None = None      # the words it answers: dropped once they are no longer the request
    repeat: bool = False              # run again and again until told to stop


@dataclass
class _Run:
    """What the last request that finished did, so "again" can do it once more.

    lines: the action lines it carried out, in the order they ran. at: when it finished, on the
    same clock as the age test. has_ids: a line names an element (#N), whose id means something
    else on another screen. clean: the whole request ran, everything came out done, nothing was
    put to the user to confirm and nothing carried a risk. bundle_id: the app the actions were
    sent to, read before the first of them ran, so "again" only repeats on the screen the request
    was about.
    """
    lines: tuple[str, ...]
    at: float
    has_ids: bool
    clean: bool
    bundle_id: str = ""


# A request that finished longer ago than this is not what "again" means.
REPEAT_MAX_AGE_S = 120.0


def _repeatable_rules() -> dict:
    """data/safety.yaml: repeatable (verbs, tab words, key combos). Read once."""
    from .axtree import safety_rules
    return (safety_rules().get("repeatable") or {})


def _is_repeatable(line: str) -> bool:
    """Whether this line is harmless to run twice anywhere (data/safety.yaml: repeatable)."""
    rules = _repeatable_rules()
    action = parse_line(line)
    if action is None:
        return False
    if action.verb in rules.get("verbs", ()):
        return True
    if action.verb == "tab":
        return action.text in rules.get("tab", ())
    if action.verb == "key":
        return action.text in rules.get("key", ())
    return False


def _last_carried_out(actions: list) -> dict | None:
    """The last entry of a report that was run: a line kept only to say it was not run (planned on
    an earlier read, or for words that are no longer the request) says nothing of how it ended."""
    return next((entry for entry in reversed(actions) if entry.get("detail") not in (STALE_READ, SUPERSEDED)), None)


def _app_name(path: str) -> str:
    """The app name of a bundle path ("/Applications/Safari.app" becomes "Safari")."""
    name = path.rsplit("/", 1)[-1]
    return name[:-4] if name.endswith(".app") else name


def _write_decision(note: dict) -> None:
    """Append one decision line where the runtime keeps them: logs/decisions.jsonl."""
    from .history import decisions_path
    from .session import append_jsonl
    append_jsonl(decisions_path(), note)


def _clear_decisions() -> int:
    """Remove the decision log; what it held was learnt from past requests."""
    from .history import clear_decisions
    return clear_decisions()


class LiveCommand:
    def __init__(self, session, executor, router: Router | None = None, log=print, trigger=None, on_event=None, cloud=None,
                 plans=None, decide=None, forget=None, pointer=None, on_top=None,
                 vault_factory: Callable[[], me.Vault] | None = None):
        self._vault_factory = vault_factory or me.Vault
        self.measurement: Measurement | None = None
        self.refresh_planner: Callable[[], None] | None = None
        self.session, self.ex, self.router, self.log = session, executor, router or Router(), log
        # "abrí esto": runtime.pointer.PointerRecorder or None, and runtime.deixis.ontop.OnTop to tell a covered element
        self.pointing = Pointing(pointer, self.router, on_top=on_top)
        self.cloud = cloud                    # a Session on the cloud planner: takes what the local brain cannot do
        self.plans = plans                    # runtime.plancache.PlanCache or None: where a request ended last time
        self._decide = decide or _write_decision      # where one decision line goes; a test keeps it off the disk
        self._forget = forget or _clear_decisions     # where the decision log is cleared; a test keeps it off the disk
        self.deliberate = False               # the user addressed Freefall on purpose (held the key, said the wake phrase)
        self.on_event = on_event              # on_event(kind, data): state, transcript, action, error
        self.memory = getattr(self.router, "_memory", None)      # what this user means by a word
        self.trigger = trigger                # selector.trigger.Trigger or None
        self.pre_snap = None
        self.pre_names: tuple[str, ...] = ()  # the names the window showed when speech began (runtime/proper.py)
        self.proper_limits = proper.configured_limits()
        self.pre_heard = (None, 0)            # (the front app's watch and count, Freefall's actions) before pre_snap was read
        self.pre_read = None                  # the same, with the window pre_snap was read in (runtime/localdraft.py)
        self._lesson_allowed = False
        self.site = None                      # URL of the page in front when the command started
        self.last_site = None                 # (URL, when) of the last page this session opened
        self.last_run: _Run | None = None     # what the last request that finished did
        self.activity = Activity()
        self._button_document: object | None = None
        self._last_player_size: tuple[int, str, float] | None = None
        self.drafter = Drafter()              # plans made while the user is still speaking
        self.draft_used = False
        self.draft_calls = 0
        self._selector_lock = threading.Lock()   # the local selector never runs on two threads at once
        self._context_lock = threading.Lock()    # guards the generation of the command's speculative read
        self._context_generation = 0
        self.local_drafts = localdraft.LocalDrafts(self)   # answers kept while the user speaks
        self._last_partial = ""
        self.q: queue.Queue = queue.Queue()
        self._pending: list[Future] = []      # one completion future per action handed to the worker
        self._closed = False
        self.revision = Revision(executor.stop)   # bumped when the words change: older work never runs
        # Set while a cloud plan or a repetition runs: then, and only then, `listen` hears the audio
        # read during the command for a spoken stop.
        self.long_running = LongPhase()
        for planner_session in (session, cloud):
            if planner_session is not None:
                planner_session.revision = self.revision
                planner_session.on_picture = self._tell_looked
        self._worker = threading.Thread(target=self._work, name="actions", daemon=True)
        self._worker.start()
        self.start()

    def close(self) -> None:
        """End the worker thread (the service is being taken down) without leaving work behind."""
        if self._closed:
            return
        self._closed = True
        self._begin_context()
        self._close_sight()
        self.picture_request.close()
        self.drafter.drop()
        self.pointing.end()
        for future in list(self._pending):
            future.cancel()
        self.q.put(None)
        worker = getattr(self, "_worker", None)
        if worker is not None and worker is not threading.current_thread():
            worker.join(timeout=2.0)
        if hasattr(self, "ex") and getattr(self, "held", False):
            self._release()
        command_target.clear()
        if self.measurement is not None:
            self.measurement.close()

    def clear_history(self) -> int:
        """Forget the learnt plans, the last run "again" repeats and the decision log."""
        self.activity.clear()
        self._button_document = None
        self._last_player_size = None
        entries = self.plans.clear() if self.plans is not None else 0
        if self.last_run is not None:
            self.last_run = None
            entries += 1
        return entries + self._forget()

    def _drain(self) -> None:
        """Wait for every action submitted so far, including one the worker already took off the
        queue. The queue size alone cannot tell those apart: the completion future can."""
        for future in list(self._pending):
            try:
                future.result()
            except CancelledError:
                pass
            except Exception:  # noqa: BLE001  a job's failure is kept in its results, not raised here
                pass

    def cancel(self) -> None:
        """Close an utterance that produced no command: unstarted work is cancelled, running work
        is awaited, and inputs are released before the next command resets command-local state."""
        self._close_sight()
        self.picture_request.close()
        self.drafter.drop()
        for future in list(self._pending):
            future.cancel()
        self._drain()
        self._release()
        if self.measurement is not None:
            requested = self._heard_request or bool(self.fired)
            self.measurement.cancel(requested, sum(action.status == DONE for action in self.results))
        self.notify("state", value="idle")

    def _begin_context(self) -> int:
        """Start a new command context and return its generation; older speculative reads become stale."""
        with self._context_lock:
            self._context_generation += 1
            self.pre_snap = None
            self.pre_names = ()
            self.pre_heard = (None, 0)
            self.pre_read = None
            self.drafted_by_sight = False
            self._lesson_allowed = False
            return self._context_generation

    def _is_context_current(self, generation: int) -> bool:
        """Whether no newer command context has started since `generation`."""
        with self._context_lock:
            return not self._closed and generation == self._context_generation

    def start(self) -> None:
        """Reset command state before the first partial or typed request."""
        self._close_sight()
        self._begin_context()
        self._drain()                         # every action of the previous command has finished
        self._release()
        self.drafter.drop()
        self.revision.change()                # nothing of the previous command runs from here on
        if self.refresh_planner is not None:
            self.refresh_planner()
        if self.measurement is not None:
            self.measurement.begin()
            brain = getattr(self.session, "brain", None)
            if hasattr(brain, "measurement"):
                brain.measurement = self.measurement
        self._start_pictures()
        self._heard_request = False
        self.draft_used, self.draft_calls, self._last_partial = False, 0, ""
        self.draft_ticket: Ticket | None = None
        self.local_drafts.reset()
        self.local_drafted = False
        self._pending = []
        self.queued: dict[int, Future] = {}   # clause index -> the future of the job its rule line was handed as
        self.pinned_after_opening = False     # what is in front first, then what the command opened
        self.fired: dict[int, str] = {}       # clause index -> action line ("@brain" when the brain handled it)
        self.fired_text: dict[int, str] = {}  # clause index -> the words it was fired on
        self.remembered: dict[int, str] = {}  # clause index -> the taught name it came from
        self.results: list[_ActionResult] = []   # a new list per command,
        #                                       so a late job of the previous command writes to its own
        self.submitted = 0                    # actions handed to the worker by this command
        self.prev: dict = {}                  # clause index -> what the previous decode led to (line, or its words)
        self.acted: dict[int, bool] = {}      # clause index -> the brain did something for it
        self.brain_reports: list = []         # one session report per clause the brain handled
        self.t_ref = None                     # perf_counter of the end of speech, once known
        self.navs: list[str] = []             # the pages this command asked the browser for, in order
        self.site0 = None                     # the page in front when the command started
        self._player_origin: Binding | None = None
        self._player_destination: str | None = None
        self.halted = ""                      # why the rest of the command was not run
        self.refused = False                  # a no ends the whole command, never a replan
        self.answers: list[str] = []          # what the planner had to tell the user
        self.risky = False                    # the gate asked about one of this command's actions
        self.sent_bundle_id: str | None = None  # the app in front when the first action ran
        self.ex.browser = None
        self.ex.last_opened = None
        self.vault = self._vault_factory()
        self._hand_vault()
        reader = getattr(self.session, "reader", None)
        if reader is not None and command_target.is_enabled():
            command_target.pin(reader)

    def _start_pictures(self) -> None:
        previous = getattr(self, "picture_request", None)
        if previous is not None:
            previous.close()

        limit = int((config().get("long_task") or {}).get("pictures", MOST_PICTURES))
        limit = min(limit, getattr(self.cloud, "max_pictures", MOST_PICTURES))
        screen = PictureScreen(getattr(self.session, "reader", None), look.is_enabled)
        self.picture_request = look.PictureRequest(screen, PictureBudget(limit))
        self._reset_sight()
        for session in (self.session, self.cloud):
            if session is not None:
                session.picture_request = self.picture_request

    def _close_sight(self) -> None:
        """Close the current sight state so nothing more is claimed or delivered."""
        previous = getattr(self, "_sight", None)
        if previous is not None:
            previous.close()

    def _reset_sight(self) -> None:
        """Start a sight state for this command, retiring the previous one."""
        self._close_sight()
        if getattr(self, "_closed", False):
            return
        self._sight = SightClaim(self.picture_request)

    @property
    def pre_sight(self) -> Ahead | None:
        """The picture prepared for this command and the watch that vouches for it."""
        return self._sight.ahead

    @pre_sight.setter
    def pre_sight(self, ahead: Ahead | None) -> None:
        if getattr(self, "_closed", False):
            return
        self._sight.set_ahead(ahead)

    @property
    def _pre_sight_claimed(self) -> bool:
        return self._sight.is_claimed

    @property
    def _pre_sight_reusable(self) -> bool:
        return self._sight.is_reusable

    @property
    def _pre_sight_expired(self) -> bool:
        return self._sight.is_expired

    def _hand_vault(self) -> None:
        """Keep the utterance's vault with the executor that types and the brains that plan: no
        value the user owns leaves the Mac without a placeholder."""
        self.ex.vault = self.vault
        brains = (getattr(self.session, "brain", None), getattr(getattr(self, "cloud", None), "brain", None))
        for brain in brains:
            if brain is not None and hasattr(brain, "__dict__"):
                brain.vault = self.vault

    def _masked(self, text: str, lang: str) -> str:
        """Replace every password said out loud with a placeholder, keeping the number the same
        across the partials and the final of one utterance, before any rule or model reads it."""
        masked, secrets = me.mask_secrets(text, lang)
        self.vault.remember(secrets)
        self._hand_vault()
        return self.vault.renumber(masked, secrets)

    def _corrected(self, text: str, lang: str) -> str:
        """The proper names the speech model mis-heard, put back from the names the window showed
        when speech began (runtime/proper.py). Never inside dictated text, a recipient, an address,
        a password or a permission, and never a word that is already a command."""
        if not self.pre_names or not self.proper_limits.enabled:
            return text

        apps = tuple(getattr(self.router, "_apps_index", dict)())
        hearing = proper.Hearing(text, lang, self.pre_names, proper.known_words(lang, apps))
        corrected = proper.correct(hearing, self.proper_limits)
        if corrected.ambiguous:
            self.log("  proper   ambiguous name")

        return corrected.text

    def _note_sent_app(self) -> None:
        """Read the app in front before the request's first action runs: that is where its actions
        are sent, and where "again" may repeat them, even once one of them moves the screen."""
        if self.sent_bundle_id is None:
            self.sent_bundle_id = self._front_bundle_id()

    def _pin_opened(self, line: str, res) -> None:
        """Point the target at the app this command opened, once, so the rest works there."""
        if not command_target.is_enabled() or self.pinned_after_opening:
            return
        if not line.startswith(("open_app ", "open_url ", "open_path ")) or not res.ok:
            return
        self.pinned_after_opening = True
        path = self.ex.last_opened or ""
        if line.startswith("open_path "):
            from . import apps
            found = apps.resolve("Finder")
            path = found[0] if found else path
        reader = getattr(self.session, "reader", None)
        if reader is None or not path:
            return
        if command_target.pin(reader, app_path=path) is None:
            self.halted = "the app that was opened did not show a window"

    def _hold(self) -> None:
        """From its first action until it ends, the command is the user's to interrupt: a hand on
        the mouse or the keyboard stops what is running and what was still to come."""
        watcher = getattr(self.ex, "takeover", None)
        if watcher is not None and not self.held and not self.ex.dry_run:
            watcher.arm()
            self.held = True

    def _release(self) -> None:
        if getattr(self, "held", False):
            self.ex.takeover.disarm()
        self.held = False
        command_target.clear()

    def notify(self, kind: str, **data) -> None:
        if self._closed:
            return
        if self.on_event is not None:
            try:
                self.on_event(kind, data)
            except Exception:  # noqa: BLE001  a broken listener must not stop a command
                pass

    def _tell_looked(self, app: str, is_surface: bool) -> None:
        """Tell the client that a picture of the screen is about to be given to the planner."""
        self.notify("looked", app=app, surface=is_surface)

    def _front_url(self) -> str | None:
        try:
            from .context import front_url
            return front_url(self.session.reader)
        except Exception:  # noqa: BLE001
            return None

    def speech_started(self) -> None:
        """Speech just began. Note what is in front (a search is made in the site that is open,
        in the browser that is open) and, with a local selector, read the front app now and
        pre-compute its part of the prompt, so the decision only pays for the command's words."""
        if self._closed:
            return
        generation = self._begin_context()
        self._reset_sight()
        self.vault = self._vault_factory()
        self._hand_vault()
        self.drafter.drop()
        self.draft_used, self.draft_calls, self._last_partial = False, 0, ""
        self.local_drafts.reset()
        self.local_drafted = False
        self.notify("state", value="listening")
        from . import apps, lessons
        try:
            front = self.session.reader.front() or {}
            path = front.get("path") or ""
            browser = bool(path) and apps.is_browser(path)
        except Exception:  # noqa: BLE001
            front, path, browser = {}, "", False
        initial_window = self._front_window() if browser else None
        self.site = self._front_url() if browser else None
        self._lesson_allowed = lessons.enabled() and self._lesson_context(front, self.site, browser)
        if browser:
            self.ex.browser = path                            # the browser the user is looking at, default or not
        if not self.site and self.last_site:
            age = time.monotonic() - self.last_site[1]
            # The page this session just opened is still loading (a browser that is starting
            # is not even in front yet). With another app in front, that page is not the context.
            if age < 6 or (browser and age < 20):
                self.site = self.last_site[0]
        self.site0 = self.site
        brain = self.session.brain
        snapshot: Snapshot | None = None
        if hasattr(brain, "prime") and not self.ex.dry_run:
            if not self._is_context_current(generation):
                return
            from . import axtree
            heard = self._heard_front()
            actions_before = axtree.actions_count()
            window_before = self._front_window()
            try:
                snap = self._read_front(menus=True)
                window_after = self._front_window()
                if not self._is_context_current(generation):
                    return
                brain.prime(snap)
                snapshot = snap
            except Exception:  # noqa: BLE001
                window_after = (None, None)
                snapshot = None
            pre_read = localdraft.record(snapshot, heard, actions_before, (window_before, window_after))
            with self._context_lock:
                if self._closed or generation != self._context_generation:
                    return
                self.pre_heard = (heard, actions_before)
                self.pre_snap = snapshot
                self.pre_read = pre_read
        if not self._is_context_current(generation):
            return
        origin = self._player_origin
        if initial_window and player_key(self.site, "fullscreen") and not self.ex.dry_run:
            try:
                origin = (snapshot or self._read_front(menus=False)).binding
            except (AttributeError, RuntimeError, OSError):
                origin = None
            if (not origin or origin.window != initial_window[0] or origin.url != self.site
                    or self._front_window() != initial_window):
                origin = None
        names = self._grounded_names_of(snapshot)
        sight = self._see_ahead(snapshot)
        with self._context_lock:
            if self._closed or generation != self._context_generation:
                return
            self._player_origin = origin
            self.pre_names = names
            self.pre_sight = sight

    def _grounded_names(self) -> tuple[str, ...]:
        """The names the window shows that read as one thing: what a mis-heard word is put back
        from (runtime/screenwords.py, runtime/proper.py)."""
        return self._grounded_names_of(self.pre_snap)

    @staticmethod
    def _grounded_names_of(snapshot: Snapshot | None) -> tuple[str, ...]:
        if snapshot is None:
            return ()

        return tuple(screenwords.grounded_names(snapshot, screenwords.configured_limits(), set()))

    def _see_ahead(self, snap):
        """While the user speaks: the picture a planner will need of what is in front, when that can
        only be worked on by seeing it, taken now on a thread of its own. With it comes the app's
        count of changes before the picture: it is used only if the app reports none until then."""
        if snap is None or self.cloud is None or self.ex.dry_run or not look.is_enabled() or not look.is_needed(snap):
            return None
        from . import privacy
        if not getattr(self.cloud.brain, "sees_content", True) or privacy.is_private(self.site, (snap.app or {}).get("bundle_id")):
            return None                       # a place that is the person's own is never pictured, not even to be thrown away
        heard = self._heard_front()
        if heard is None:
            return None                       # nobody is listening to that app: its picture could not be vouched for
        taken: Future = Future()
        pictures = self.picture_request

        def take() -> None:
            try:
                taken.set_result(pictures.take(snap, lambda: heard[0].changed_since(heard[1])))
            except Exception:  # noqa: BLE001 - the picture is taken again when it is needed
                taken.set_result(None)

        threading.Thread(target=take, name="see-ahead", daemon=True).start()
        return taken, heard

    def _claim_pre_sight(self, snapshot: Snapshot, picture: look.Picture | None) -> bool:
        """Consume the prepared picture's ticket once for one planner call."""
        if getattr(self, "_closed", False):
            return False
        return self._sight.claim(snapshot, picture)

    def _is_sight_live(self, sight: SightClaim) -> bool:
        """Whether this sight state still belongs to the command and is open."""
        return not getattr(self, "_closed", False) and sight is self._sight and sight.is_active

    def _seen_ahead(self):
        """(the read, its picture) made while the user spoke, when the app has reported no change
        since and nothing was done yet; None otherwise. The read is reused without the picture
        when that picture was already claimed or its capture wait already expired."""
        if getattr(self, "_closed", False):
            return None
        sight = self._sight
        snap = self.pre_snap
        ahead = sight.take_ahead()
        if ahead is None or snap is None or self.submitted or self.brain_reports:
            return None
        taken, (watch, mark) = ahead
        if watch.changed_since(mark) or not self._is_sight_live(sight):
            return None
        if sight.is_claimed:
            return (snap, None) if sight.is_reusable and self._is_sight_live(sight) else None
        if not taken.done() and sight.is_expired:
            return (snap, None) if self._is_sight_live(sight) else None
        try:
            picture = taken.result(timeout=_SEEN_AHEAD_WAIT_IN_SECONDS)
        except TimeoutError:
            if not self._is_sight_live(sight) or watch.changed_since(mark):
                return None
            return (snap, None) if self._is_sight_live(sight) else None
        except Exception:  # noqa: BLE001
            return None
        if picture is None or not self._is_sight_live(sight):
            return None
        if watch.changed_since(mark) or not self._is_sight_live(sight):
            return None
        return (snap, picture)

    def _is_pre_read_current(self) -> bool:
        """Whether the read taken when speech began still shows the app: its watch reported no change
        since the mark taken before that read, and Freefall has not acted since."""
        from . import axtree
        heard, actions = self.pre_heard
        if heard is None:
            # Nobody listens to that app. A plan drafted from the words alone keeps running on that
            # read as before (drafting it is off as shipped); one drafted by sight is never made
            # without a watch (runtime/live.py: `_draft_plan`).
            return True

        watch, mark = heard
        return not watch.changed_since(mark) and axtree.actions_count() == actions

    def _pre_read_stands(self) -> bool:
        """Whether the read taken when speech began is still the screen in front: the same app and
        focused window, its watch alive with no change, and no action of Freefall's since. Without a
        watch, or when any of that cannot be told, it does not stand (runtime/localdraft.py)."""
        from . import axtree
        return localdraft.stands(self.pre_read, self.session.reader, axtree.actions_count())

    def _pre_read_usable(self) -> bool:
        """Whether the read taken when speech began may still be handed to the session as its first
        read: with a local draft on and a watch, the checks that keep a draft; with the local draft
        off, or without a watch, as before, on the words alone (a plan from the words is made
        without a watch at all)."""
        if not self._draft_settings().get("local", False):
            return True
        if self.pre_read is None or self.pre_read.watch is None:
            return True
        return self._pre_read_stands()

    def should_close(self, text: str, lang: str, quiet_ms: float) -> bool:
        """End the utterance early: after a short pause, when the rules cannot finish the command
        and the trigger says what was heard is a complete command."""
        if self.trigger is None or quiet_ms < config().get("soft_close_ms", 160) or not text.strip():
            return False
        steps = self.router.parse(text, lang, final=True)
        if not any(s.status == BRAIN for s in steps):
            return False                      # the rules handle it, with their own timing
        return self.trigger.act_now(text, lang)

    def _submit(self, line: str, lang: str, clause: int | None = None, repeat: bool = False) -> None:
        """Hand one action to the worker and keep a future for it, so a later clause can wait
        for it even after the queue itself is empty."""
        future: Future = Future()
        self._pending.append(future)
        if clause is not None:
            self.queued[clause] = future
        self.q.put(_Job(line, lang, self.results, future, self.revision.ticket(clause), repeat))

    def _work(self) -> None:
        while True:
            job = self.q.get()
            if job is None:
                self.q.task_done()
                return
            if not job.future.set_running_or_notify_cancel():
                self.q.task_done()
                continue
            try:
                line, lang, results = job.line, job.lang, job.results
                t0 = time.perf_counter()
                try:
                    if self.halted:
                        # Nothing else of a command that already stopped runs on whatever is in front.
                        results.append(_ActionResult(line, "skipped", self.halted, None, t0, time.perf_counter()))
                        continue
                    if job.ticket is not None and not self.revision.is_current(job.ticket):
                        self.log(f"  skipped  {line.split(' ')[0]}   [fast: {SUPERSEDED}]")   # reported as a misfire
                        continue
                    self._note_sent_app()
                    if job.repeat:
                        self._run_repeating(job, t0)
                        continue
                    res = self._run_rule(job)
                    results.append(_ActionResult(line, res.status, res.detail, res.risk, t0, time.perf_counter()))
                    if res.risk:
                        self.risky = True
                    if res.status == REFUSED:
                        self.refused, self.halted = True, "the user said no"      # a no ends the whole command
                    if res.status == DONE and line.startswith("open_url "):
                        self.last_site = (line[len('open_url "'):-1], time.monotonic())   # context only once it happened
                    if res.detail == "its window was closed":
                        self.halted = res.detail
                    if res.fallback == "new tab":
                        self.notify("error", message="the browser did not accept the address in its open tab (allow this app to "
                                                     "control it in System Settings > Privacy & Security > Automation): a new tab was opened")
                    from .session import public_action_line
                    shown = public_action_line(line)
                    self.notify("action", line=shown, status=res.status,
                                description=line_description(line, lang, res.label),
                                app=res.app or None)
                    self.log(f"  {res.status:8s} {shown}   [fast]")
                    self._pin_opened(line, res)
                except Exception as e:  # noqa: BLE001
                    results.append(_ActionResult(line, "failed", f"{type(e).__name__}: {e}", None, t0,
                                                 time.perf_counter()))
            finally:
                self.q.task_done()
                if not job.future.done():
                    job.future.set_result(None)

    def _run_rule(self, job: _Job) -> Result:
        action = parse_line(job.line)
        if job.line not in _PLAYER_SIZE_LINES or self.ex.dry_run:
            result = self.ex.run(action, None, job.lang, wait=False)
            if action.verb == "open_url":
                self._player_destination = action.text if result.status == DONE else ""
            return result

        snapshot = self._read_fresh()
        origin, binding = self._player_origin, snapshot.binding
        expected = self.site if self._player_destination is None else self._player_destination
        url = self._front_url()
        window, number = self._front_window()
        identity = Page(snapshot, url, number).identity()
        if (identity is None or url != expected or not binding or binding.url != url
                or not origin or origin.window != window or binding.window != window
                or binding.page is None or binding.page != origin.page
                or not binding.matches(self.session.reader.ax, snapshot.app["pid"])):
            self.halted = "the video page changed or could not be identified"
            return Result(FAILED, job.line, self.halted)

        previous = self._last_player_size
        if previous and previous[:2] == (identity, job.line) and time.monotonic() < previous[2]:
            return Result(NOOP, job.line, "the player size change is already pending")

        result = self.ex.run(action, snapshot, job.lang, wait=False)
        if result.status == DONE and result.detail != f"the player is already {PLAYER_WANTS[action.text]}":
            self._last_player_size = (identity, job.line, time.monotonic() + _PLAYER_TRANSITION_SECONDS)

        return result

    def _run_repeating(self, job: _Job, t0: float) -> None:
        """A line said with "until I tell you to stop": run again and again through the same gate,
        while `listen` hears for a spoken stop. The report and the client get the first run and,
        once it ends, how many more there were and why they ended."""
        action = parse_line(job.line)

        def run_once() -> Result:
            res = self.ex.run(action, None, job.lang, wait=False)
            self.risky = self.risky or bool(res.risk)
            return res

        with self.long_running.held():
            repetition = repeat_until_told(run_once, lambda: self._why_repetition_ends(job),
                                           pacing_from(config().get("repeat") or {}))
        self._report_repetition(job, repetition, t0)

    def _why_repetition_ends(self, job: _Job) -> str:
        """Why a repetition has to end now: a stop (said, a double Escape, a hand on the Mac), or
        a command that was halted or whose words changed; "" while it may go on."""
        if self.ex.stop.is_set():
            return TOLD_TO_STOP
        if self.halted or (job.ticket is not None and not self.revision.is_current(job.ticket)):
            return HALTED
        return ""

    def _report_repetition(self, job: _Job, repetition: Repetition, t0: float) -> None:
        """One result for the first run and one for the rest, with how many there were: a long
        repetition does not flood the report or the client."""
        from .session import public_action_line
        first, shown = repetition.first, public_action_line(job.line)
        description = line_description(job.line, job.lang, first.label)
        job.results.append(_ActionResult(job.line, first.status, "repeating until told to stop", first.risk, t0,
                                         t0 + first.ms / 1e3))
        self.notify("action", line=shown, status=first.status, description=description, app=first.app or None)
        self.log(f"  {first.status:8s} {shown}   [fast, repeating]")
        if repetition.last.status == REFUSED:
            self.refused, self.halted = True, "the user said no"
        if first.status != DONE:
            return

        status = summary_status(repetition)
        detail = f"{repetition.runs - 1} more times, until {repetition.ended_by}"
        job.results.append(_ActionResult(job.line, status, detail, repetition.last.risk, t0, time.perf_counter()))
        self.notify("action", line=shown, status=status, description=description, app=first.app or None,
                    count=repetition.runs)
        self.log(f"  {status:8s} {shown} x{repetition.runs}   [{repetition.ended_by}]")

    def _fire(self, steps, lang: str, settled: bool, confident: bool = True, fresh: bool = True, final: bool = False) -> None:
        """Run the clauses that are ready, in spoken order, each one once.

        A clause the rules resolve goes to the worker. A clause that needs the brain runs here,
        on the screen the previous clauses left, while the user may still be speaking the next.

        The words of a sentence keep changing while it is spoken, also the early ones ("Avris
        Afari y" becomes "abrí Safari y" three decodes later). So before the final transcript a
        clause is acted on only when two different decodes in a row (fresh: this call brings a
        new one) agree on it; the last clause, still being spoken, also needs a confident last
        word or a short silence (settled); and words that are not a command we recognise wait
        for the final transcript, because that is what a mis-heard clause looks like."""
        if self.site0 is None and not self.ex.dry_run and any(step.line in _PLAYER_SIZE_LINES for step in steps):
            self.site0 = self.site
            self._player_origin = self._read_front(menus=False).binding
        prev = self.prev
        if fresh:
            self.prev = {s.index: (s.line if s.status == READY else fold(s.text)) for s in steps}
        for s in steps:
            if self.halted or self.ex.stop.is_set():
                return
            if s.index in self.fired and not (fresh and not final and self._released(s)):
                continue
            last = s.index == len(steps) - 1
            if s.status not in (READY, BRAIN):
                break
            if not final and (s.repeat or s.intent in ("player", "control", "goal")):
                break                                 # a repetition starts once the sentence has ended
            agreed = fresh and prev.get(s.index) == (s.line if s.status == READY else fold(s.text))
            if not final:
                if last and not (settled or (agreed and confident)):
                    break
                if not last and not agreed:
                    break
                if s.status == BRAIN and (s.intent == "none" or (self.cloud is not None and self.router.task_like(s.text, lang))):
                    break                             # ... and what looks like part of a task waits to be planned whole
            if s.intent == "open":
                self.last_site = None                 # going somewhere else: the old page is no longer the context
            if s.status == READY and s.recipe:
                self.fired[s.index], self.fired_text[s.index] = "@recipe", s.text
                self._hold()
                self._recipe(s, lang, read_each_line=s.intent == "repeat")
            elif s.status == READY and final and self._superseded(s, steps):
                # "search X and sort by price": the address of the sorted results follows at
                # once and contains this one. Only the last is gone to (two navigations a tenth
                # of a second apart race, and the shop answered with its home page).
                self.fired[s.index], self.fired_text[s.index] = s.line, s.text
            elif s.status == READY:
                if s.line in _PLAYER_SIZE_LINES and self.fired.get(s.index - 1) == s.line:
                    self.fired[s.index], self.fired_text[s.index] = s.line, s.text
                    continue
                if s.line.startswith("window ") and not self._opened_app_in_front():
                    return                                 # the window that is moved is the one the request was about
                self.fired[s.index], self.fired_text[s.index] = s.line, s.text
                if s.remembered:
                    self.remembered[s.index] = s.remembered
                if s.line.startswith("open_url "):
                    self.navs.append(s.line[len('open_url "'):-1])
                self.submitted += 1
                self._hold()
                self._submit(s.line, lang, s.index, s.repeat)
                if s.follow:
                    self._follow(s, lang)             # "play X": once the results are there, the first of them
            else:
                self.fired[s.index], self.fired_text[s.index] = "@brain", s.text
                self._hold()
                before = len(self.brain_reports)
                self._brain_clause(s, lang)
                self.acted[s.index] = any(r.executed for r in self.brain_reports[before:])

    def _released(self, step) -> bool:
        """Whether a fresh partial that gives the last fired rule clause another line released it,
        the rule _reconcile applies at the final: its job is dropped before the worker takes it,
        and the corrected clause fires in its place. A job already taken is left to _reconcile."""
        line = self.fired[step.index]
        if step.status != READY or step.line == line or line.startswith("@") or step.index != max(self.fired):
            return False

        future = self.queued.get(step.index)
        if future is None or not future.cancel():
            return False

        self.revision.change(step.index)
        del self.fired[step.index]
        return True

    def _superseded(self, s, steps) -> bool:
        """Whether this step's page is replaced at once by the next step's finer address of the
        same results (the next is ready, not yet run, and its address starts with this one)."""
        nxt = next((x for x in steps if x.index == s.index + 1), None)
        if nxt is None or nxt.status != READY or nxt.index in self.fired or s.follow or nxt.recipe:
            return False
        a, b = s.line or "", nxt.line or ""
        return a.startswith('open_url "') and b.startswith('open_url "') and len(b) > len(a) and b.startswith(a[:-1])

    def _opened_app_in_front(self) -> bool:
        """Whether the app the request opened is the one in front, so a `window` clause moves that
        app's window. False when there is nothing to move it on: an earlier step failed, the app
        last opened is not the one the open asked for, or it never came to the front. A request
        that opened nothing moves the window that was in front when the request started."""
        if self.submitted == 0 or self.ex.dry_run:
            return True
        self._drain()
        failed = next((f"{line} -> {status}: {detail}" for line, status, detail, *_ in self.results
                       if status != DONE), "")
        if failed:
            self.halted = f"the step before the window did not happen ({failed})"
            return False
        asked = self._app_the_request_opened()
        if asked is None:
            return True                 # nothing was opened: the window in front is the one the request started on
        opened = self.ex.last_opened or ""
        if not opened or not asked or fold(_app_name(opened)) != fold(asked):
            self.halted = "the app the request opened is not the one in front"
            return False
        if not self.ex.wait_front(opened, timeout=6.0):
            self.halted = "the app that was opened did not come to the front"
            return False
        return True

    def _app_the_request_opened(self) -> str | None:
        """The name of the app the request's last open asked for: an app's name, the browser's for
        a page, "" for a folder (whose app is not named), None when the request opened nothing."""
        line = next((fired for fired in reversed(list(self.fired.values()))
                     if fired.startswith(("open_app ", "open_url ", "open_path "))), "")
        if line.startswith("open_app "):
            return line[len('open_app "'):-1]
        if line.startswith("open_url "):
            return _app_name(self.ex.browser or "")
        return "" if line else None

    @staticmethod
    def _page(url: str | None) -> str:
        """An address reduced to what tells two pages apart."""
        u = (url or "").strip().lower()
        u = u.split("://", 1)[-1]
        u = u[4:] if u.startswith("www.") else u
        return u.rstrip("/")

    def _wait_navigation(self, timeout: float) -> bool:
        """Wait until the browser shows the last page this command asked for, and not still the
        one before. False only when the browser verifiably never left the page it started on."""
        target, start = self._page(self.navs[-1]), self._page(self.site0)
        old = [start] + [self._page(u) for u in self.navs[:-1]]
        if target == start:
            return True                                           # asked for the page it was on
        deadline = time.monotonic() + timeout
        cur = None
        while not self.ex.stop.is_set():
            cur = self._page(self._front_url())
            # Going "up" (from a page of a site to its home) the old address starts with the new
            # one: the page that was there is not the page that was asked for, so it has to change.
            still_old = bool(cur) and cur != target and any(o and cur == o for o in old)
            if cur and not still_old and (cur.startswith(target) or not any(
                    o and (cur == o or cur.startswith(o + "/") or cur.startswith(o + "?")) for o in old)):
                return True                                       # there, or somewhere new (a redirect)
            if time.monotonic() >= deadline:
                break
            self.session.reader.pump(0.1)
        return not (cur and start and cur == start)

    def _settle(self, timeout: float = 5.0) -> str:
        """Wait for what the previous clauses started: the worker's actions, the app coming to the
        front, the navigation, and a window or page that is still changing (runtime/ready.py
        returns as soon as two reads in a row agree, and for a page, once it shows content).
        Returns why the screen is not the one the next clause expects, or "" when it is."""
        heard = self._heard_front()            # before waiting for what was started: what the app says from here on counts
        self._drain()
        if command_target.window_closed():
            return "its window was closed"
        if self.ex.dry_run:
            return ""
        failed = next((f"{line} -> {status}: {detail}" for line, status, detail, *_ in self.results
                       if status != DONE), "")
        if failed:
            return f"an earlier step did not happen ({failed})"
        import functools
        from . import axtree, ready
        if self.ex.last_opened and not self.ex.wait_front(self.ex.last_opened, timeout=8.0):
            return "the app that was opened did not come to the front"
        capture = functools.partial(axtree.capture, menus=False, max_nodes=900, budget_s=0.6)
        if bool(self.ex.browser) and self.ex.last_opened == self.ex.browser:
            if self.navs and not self._wait_navigation(timeout):
                return "the browser did not go to the page"
            page = self._page_quiet(capture, heard, timeout)
            if page is None:
                page = ready.wait_page(self.session.reader, capture, timeout_s=timeout, min_web=3, interval_s=0.15).get("snapshot")
            self._prime_later(page)
        else:
            ready.wait_stable(lambda: capture(self.session.reader), timeout_s=min(timeout, 2.5), interval_s=0.15,
                              accept=lambda snap: bool(snap.scope) or len(snap.elements) > 3)
        return ""

    def _heard_front(self):
        """The watch of the app in front and its count now (runtime/screencache.py), or None."""
        listen = getattr(self.session, "_listen", None)
        try:
            return listen(None, front=True) if listen is not None else None
        except Exception:  # noqa: BLE001  listening is a way to wait less, never a reason to fail
            return None

    def _front_window(self) -> tuple[object | None, int | None]:
        """The focused window of the app in front and the number the system gives it, now: what a
        read made a moment ago belongs to (runtime/localdraft.py)."""
        try:
            front = self.session.reader.front() or {}
            pid = int(front.get("pid") or 0)
        except Exception:  # noqa: BLE001  an app that cannot be asked shows no window
            return (None, None)
        return command_target.window_of(self.session.reader, pid) if pid else (None, None)

    def _page_quiet(self, capture, heard, timeout: float, min_web: int = 3):
        """The page in front, read once, when the browser itself tells it is there and has stopped
        filling in: it reported changes since the page was asked for, and then said nothing for
        the whole of one read that found content. That is one read where comparing two takes two
        (0.7 s each on a heavy page). None when the browser has reported nothing at all (its
        silence proves nothing: the two reads are compared, as before) or time ran out."""
        if heard is None or not (config().get("waits") or {}).get("page_events", True):
            return None
        watch, since = heard
        deadline = time.monotonic() + timeout
        while not self.ex.stop.is_set() and time.monotonic() < deadline:
            if not watch.changed_since(since):
                return None
            mark = watch.mark()
            snap = capture(self.session.reader)
            if has_content(snap, min_web) and not watch.changed_since(mark):
                return snap
            self.session.reader.pump(0.05)
        return None

    def _prime_later(self, snap) -> None:
        """Embed the labels of the page that was just waited for while the next read of it is
        made: on a page of 531 labels the embedding is 0.67 s (measured), and the read that
        follows is as long, so the decision finds them done."""
        prime = getattr(self.session.brain, "prime", None)
        if snap is None or prime is None or self.ex.dry_run:
            return

        def run():
            try:
                with self._selector_lock:
                    prime(snap)
            except Exception:  # noqa: BLE001  priming is a head start, never a reason to fail
                pass
        threading.Thread(target=run, name="freefall-prime", daemon=True).start()

    def _brain_clause(self, step, lang: str) -> None:
        """One clause, decided by the brain on the current screen and executed."""
        if self.ex.stop.is_set() or self.halted:
            return
        if command_target.window_closed():
            self.halted = "its window was closed"
            return
        self._note_sent_app()
        self.notify("state", value="thinking")
        shape = self._point_shape(step, lang)
        had_fast = self.submitted > 0         # counted at submission: a job the worker has taken still counts
        if had_fast or self.brain_reports:
            why = self._settle()
            if why:
                self.halted = why
                return
        if self.ex.stop.is_set():
            return
        snap = self.pre_snap if not (had_fast or self.brain_reports) and self._pre_read_usable() else None
        done = [line for line, status, *_ in self.results if status == DONE] + [x for r in self.brain_reports for x in r.executed]
        t0 = self.t_ref if self.t_ref is not None else time.perf_counter()
        if step.intent == "answer":
            self._answer_clause(step, lang, t0)
            return
        if shape is None and self._pointed_at(step, lang, snap, t0):
            return
        if shape is None and step.control is not None:
            if not self._pre_read_stands() or snap is None:
                snap = self._screen()
            if self._button_clause(step, lang, snap):
                return
        if shape is None and self._drawn_name(step, lang, snap, t0):
            return
        if step.ordinal and not self.ex.dry_run and shape is None:
            r = self._nth_result(step, lang, t0)
            if r is not None:
                self.brain_reports.append(r)
                return
        if step.intent == "open" and not step.ordinal and not self.ex.dry_run and shape is None:
            r = self._named_result(step, lang, t0)
            if r is not None:
                self.brain_reports.append(r)
                return
        if shape is None and not step.control and self._replay(step, lang, t0):
            return                            # asked before, here: straight to where it ended, nobody is asked
        brain = self.session.brain
        if hasattr(brain, "min_confidence"):
            brain.min_confidence = self._selector_confidence(step)
        if shape is not None:
            self._pointed_clause(step, lang, t0, done, shape)
            return
        forbid, named = self._clause_forbid(step)
        bypasses_local = step.intent == "task" or self._only_by_sight(step, snap)
        if bypasses_local and not self._private_front() and not step.is_private:
            from .session import Report
            r = Report(lang=lang, transcript=step.text)       # nothing is asked of the selector: the planner plans it
            brain = object()
        else:
            draft = self.local_drafts.usable(step, lang) if snap is self.pre_snap else None
            if draft is None:
                r = self.session.handle(step.text, lang, t0, history=done, first_snap=snap, forbid=forbid, permit=named)
            else:
                r = self.session.handle(step.text, lang, t0, history=done, first_snap=snap, forbid=forbid, permit=named,
                                        first_plan=iter(draft.lines))
                if not done and self._first_ran_drafted(r):
                    self.local_drafted = True
        r.t0 = t0
        route = "local"
        first = getattr(brain, "last", None)
        note = {"intent": step.intent, "words": len(step.text.split()), "confidence": getattr(first, "confidence", None),
                "needed": getattr(brain, "min_confidence", None), "local_did": not self._nothing_done(r)}
        if self._beyond_local(step, r):
            # The cloud planner first, when it may be asked: it is the quickest way to an answer.
            # (In the owner's test the two local retries that used to come before it were what
            # made a request that needed the cloud feel slow.)
            r = self._escalate(step, r, lang, t0, done, forbid, named)
            route = "cloud"
        settled = route == "cloud" and (r.finished or bool(getattr(r, "answer", "")))
        if settled:
            pass                # the planner looked and said there is nothing (more) to do: that is an answer too
        elif self._nothing_done(r) and step.intent != "none" and not self.ex.dry_run:
            # Nobody with a name for it answered: look at the window itself. First the text in
            # its pixels, then a vision model for a control that is only an icon, then further
            # down the page. All of it on this Mac.
            again = self.session.handle(step.text, lang, t0, history=done + r.executed, forbid=forbid, look=True)
            r = self._merged(r, again, t0)
            route += "+look"
            if self._nothing_done(r):
                self._point(step, r, lang, t0)
            if self._nothing_done(r):
                r = self._search_below(step, r, lang, t0, done, forbid)
                route += "+scroll"
        if getattr(r, "refused", False):
            self.refused = True
            self.halted = "the user said no"
        self._note(note, route, r)
        self._send_search(step, r, lang)
        self.brain_reports.append(r)

    def _answer_clause(self, step: Step, lang: str, t0: float) -> None:
        from .session import Report

        local = Report(lang=lang, transcript=step.text)
        if self._beyond_local(step, local):
            report = self._escalate(step, local, lang, t0, [], (), learn=False)
        else:
            report = self.session.handle(step.text, lang, t0)
            if report.answer:
                self.answers.append(report.answer)
                self.notify("answer", text=report.answer, lang=lang)

        self.brain_reports.append(report)

    def _button_clause(self, step: Step, lang: str, snapshot: Snapshot) -> bool:
        """Press a unique on-screen button, keeping ambiguous close and play requests local."""
        request = step.control
        if request is None:
            return False

        binding = snapshot.binding
        document = binding.page if binding else None
        if request.target is Target.PREVIOUS and (document is None or document != self._button_document):
            self.activity.clear()
        self._button_document = None

        page = Page(snapshot, self._front_url(), self._front_window()[1])
        matches = self.activity.candidates(page, request)
        if len(matches) == 1:
            action = Action("press", target=matches[0].id)
        elif not matches and request.target is Target.NAMED:
            return False
        elif not matches and request.target is Target.PLAY and player_key(page.url, "resume"):
            action = Action("key", text="player.resume")
        else:
            self.halted = "could not identify a single visible button"
            return True

        started = self.t_ref if self.t_ref is not None else time.perf_counter()
        result = self.ex.run(action, snapshot, lang)
        if matches and result.status == DONE and not result.risk and request.target is not Target.CLOSE:
            self.activity.remember(page, matches[0])
            self._button_document = document if page.identity() is not None else None

        if not result.ok and result.status != REFUSED:
            self.halted = result.detail or "the button could not be pressed"
        self.brain_reports.append(self._result_report(step, lang, started, result, result.detail))
        return True

    @staticmethod
    def _first_ran_drafted(report) -> bool:
        """Whether the first action that ran in this report came from the plan handed in (the
        draft): a drafted line that failed, or one the session ran after planning again, is not
        one, and a drafted line the session expanded still is."""
        first = next((action for action in report.actions if action["status"] == DONE), None)
        return first is not None and bool(first.get("drafted"))

    def _pointed_at(self, step, lang: str, snap, t0: float) -> bool:
        """"Abrí esto", "pegalo acá": the element the pointer was on while the word was said is
        acted on as if it had been named, through the same executor and gate (runtime/deixis).
        False when the clause points at nothing: it then goes the usual way."""
        pointed = self.pointing.resolve(step.text, lang, lambda: snap if snap is not None else self._screen())
        if pointed is None:
            return False
        from .session import Report
        report = Report(lang=lang, transcript=step.text)
        report.t0 = t0
        carry_out(pointed, self.ex, report)
        if report.refused:
            self.refused, self.halted = True, "the user said no"
        timing = "exact" if pointed.is_exact else "approximate"
        self._note({"intent": step.intent, "words": len(step.text.split()),
                    "deixis": {"resolved": pointed.targets, "time": timing}}, "pointer", report)
        self.brain_reports.append(report)
        return True

    def _drawn_name(self, step, lang: str, snap, t0: float) -> bool:
        """"Apretá el botón Pause" on a surface, where the button is only drawn: its words are read
        on this Mac and that place is clicked, through the same executor and gate, with no model and
        no picture sent (runtime/surfacewords.py). False when the clause is not a press, a control
        with that name exists, or the words are not there exactly once: it then goes the usual way."""
        if snap is None or self.ex.dry_run:
            return False
        board = next((e for e in snap.elements if e.kind == surface.SURFACE_KIND and not e.seen and e.frame), None)
        said = surfacewords.pressed_words(step.text, lang) if board is not None else None
        if said is None or self._names_a_control(step, snap):
            return False
        found = surfacewords.named(surfacewords.drawn((snap.app or {}).get("pid"), board.frame), said)
        if found is None:
            return False
        _, place = found
        line = f"press #{board.id} {round(place[0] + place[2] / 2 - board.frame[0])} {round(place[1] + place[3] / 2 - board.frame[1])}"
        from .deixis.schema import Pointed
        from .session import Report
        report = Report(lang=lang, transcript=step.text)
        report.t0 = t0
        carry_out(Pointed((line,), 1, True, snap), self.ex, report)
        for action in report.actions:
            action["detail"] = "read on the surface"
        if report.refused:
            self.refused, self.halted = True, "the user said no"
        self._note({"intent": step.intent, "words": len(step.text.split())}, "surface", report)
        self.brain_reports.append(report)
        return True

    def _names_a_control(self, step, snap) -> bool:
        """Whether every word of the name of a control on screen was said: it is that control."""
        said = set(fold(step.text).split())
        for element in snap.elements:
            if element.kind in ("menu", surface.SURFACE_KIND) or not element.label:
                continue
            name = {word for word in fold(element.label).split() if len(word) >= 3}
            if name and name <= said:
                return True
        return False

    def _point_shape(self, step, lang: str) -> str | None:
        """The mark this clause asks for, when it asks to be shown something instead of done."""
        recognizes = getattr(self.router, "point_shape", None)
        return None if recognizes is None else recognizes(step.text, lang)

    def _pointed_clause(self, step, lang: str, t0: float, done: list, shape: str) -> None:
        """"Where is the export button": the element is found as if it were to be pressed, and
        drawn on instead. Nothing of a pointing request may act on the screen: every proposed line
        that is not a mark or a note is dropped before it runs."""
        local = self.session.brain
        local_wrapped = marks.PointingBrain(local, shape)
        cloud = self.cloud.brain if self.cloud is not None else None
        self.session.brain = local_wrapped
        if self.cloud is not None:
            self.cloud.brain = marks.PointingBrain(cloud, shape)
        try:
            r = self.session.handle(step.text, lang, t0, history=done)
            if self._beyond_local(step, r):
                r = self._escalate(step, r, lang, t0, done, (), None, learn=False)
        finally:
            self.session.brain = local
            if self.cloud is not None:
                self.cloud.brain = cloud
        first = getattr(local, "last", None)
        self._note({"intent": step.intent, "words": len(step.text.split()), "confidence": getattr(first, "confidence", None),
                    "needed": getattr(local, "min_confidence", None), "local_did": not self._nothing_done(r)}, "point", r)
        self.brain_reports.append(r)

    def _search_below(self, step, first, lang: str, t0: float, done: list, forbid: tuple):
        """What was asked for is not on screen and nobody else can be asked (no cloud model, or a
        private page): scroll down a page at a time and ask the local brain again, a few times.
        When it is not found the page is put back where it was."""
        pages = int(config().get("scroll_search_pages", 3))
        r, moved = first, 0
        for _ in range(pages):
            if self.ex.stop.is_set() or self.ex.run(parse_line("scroll down"), None, lang).status != DONE:
                break
            moved += 1
            self.session.reader.pump(0.35)                # the scroll animates
            again = self.session.handle(step.text, lang, t0, history=done, forbid=forbid)
            r = self._merged(r, again, t0)
            if not self._nothing_done(r):
                return r
        for _ in range(moved):
            if self.ex.stop.is_set():
                break
            self.ex.run(parse_line("scroll up"), None, lang)
        return r

    def _point(self, step, r, lang: str, t0: float) -> None:
        """Nothing with a name answered the request, in the tree or in the window's text. A local
        vision model is shown the window and asked where the thing is; when its point lands on a
        control without a name, that control is pressed (through the same gate as any press)."""
        from . import axtree, vision
        try:
            snap = axtree.capture(self.session.reader, menus=False)
            if self.measurement is None:
                el = vision.point_at(snap, self.session.reader, step.text)
            else:
                locate = functools.partial(vision.locate, measurement=self.measurement)
                el = vision.point_at(snap, self.session.reader, step.text, locate=locate)
        except Exception:  # noqa: BLE001  looking is a last resort: failing to look is not an error of the command
            return
        if el is None or self.ex.stop.is_set():
            return
        snap.add([el])
        res = self.ex.run(parse_line(f"press #{el.id}"), snap, lang)
        r.actions.append({"line": res.action, "status": res.status, "detail": "pointed at on the screen", "fallback": res.fallback,
                          "risk": res.risk, "ms": res.ms, "label": res.label, "app": res.app,
                          "t": round((time.perf_counter() - t0) * 1e3 - res.ms, 1)})
        if res.status == REFUSED:
            r.refused = True
            self.refused, self.halted = True, "the user said no"

    @staticmethod
    def _named(heard: str, action) -> bool:
        """Whether what an `open_*` line opens was named in what was heard. A sentence whose verb
        we do not recognise may not open things on a guess (a mis-heard sentence once opened
        System Settings), but "abr la calculadora" names the calculator: that is not a guess."""
        from . import apps
        said = " " + " ".join(_WORDS.findall(fold(heard))) + " "
        if action.verb == "open_app":
            found = apps.resolve(action.text or "")
            if found is None:
                return False
            names = {fold(n) for n, path in apps.index().items() if path == found[0]} | {fold(action.text or "")}
            return any(len(n) >= 3 and f" {n} " in said for n in names)
        if action.verb == "open_url":
            from .fast import config
            url = (action.text or "").rstrip("/")
            return any(len(n) >= 3 and f" {n} " in said for n, u in config()["sites"].items() if u.rstrip("/") == url)
        return False

    def _note(self, note: dict, route: str, r) -> None:
        """One line per decision in decisions.jsonl: how sure the local brain was, who ended up
        deciding and whether anything was done. No words, no labels: enough to see why a request
        ended in nothing without keeping what was said."""
        try:
            front = (self.session.reader.front() or {}).get("bundle_id", "")
        except Exception:  # noqa: BLE001
            front = ""
        note.update(time=round(time.time(), 3), route=route, did=not self._nothing_done(r), front=front,
                    private=self._private_front() if not self.ex.dry_run else None,
                    draft=self.draft_used, draft_calls=self.drafter.calls, local_draft=self.local_drafted,
                    lines=[a["line"].split(" ")[0] + ":" + a["status"] for a in r.actions])
        self._decide(note)

    def _nothing_done(self, r) -> bool:
        last = _last_carried_out(r.actions)
        if r.stopped or getattr(r, "refused", False) or self.ex.stop.is_set() or r.error:
            return False
        return last is None or last["status"] not in (DONE, "noop", "skipped")

    def _beyond_local(self, step, r) -> bool:
        """Whether the local brain could not do this clause and the cloud planner should: it
        answered that the command is unfinished, it was not sure, or what it tried did not
        work. Never after a no or a stop. A sentence whose verb the rules do not know goes too
        (in the owner's first test of the app, 26 of 46 decisions ended with nothing done and
        nobody else asked): the planner is told that what is not a command gets no action, and
        it may still open only what the sentence names."""
        if self.cloud is None or self.ex.dry_run:
            return False
        if r.stopped or getattr(r, "refused", False) or self.ex.stop.is_set():
            return False
        last = _last_carried_out(r.actions)
        opened_choices = (last is not None and last["status"] == DONE and str(last.get("line") or "").startswith("press ")
                          and last.get("kind") in ("popup", "menubutton", "combobox", "disclosure") and step.intent != "none")
        if not (last is None or last["status"] not in (DONE, "noop") or bool(r.error) or opened_choices):
            return False                          # ... or it pressed what only opens a list: the choice is still to be made
        if self._private_front() or step.is_private:
            reason = "this search or playback target is private" if step.is_private else "this page or app is private"
            self.notify("error", message=f"{reason}: it is not sent to the cloud model, and the local model could "
                                         "not do what was asked")
            return False
        return True

    @staticmethod
    def _lesson_context(front: dict, site: str | None, browser: bool = False) -> bool:
        from . import privacy

        bundle = front.get("bundle_id")
        if not bundle or (not site and (browser or bundle in (config().get("browser_bundles") or []))):
            return False

        return not privacy.is_private(site, bundle)

    def _private_front(self) -> bool:
        """Whether what is in front must stay on the Mac (a bank, a government site, mail...)."""
        from . import privacy
        try:
            bundle = (self.session.reader.front() or {}).get("bundle_id")
        except Exception:  # noqa: BLE001
            bundle = None
        return privacy.is_private(self._front_url(), bundle)

    def private_in_front(self) -> bool:
        """Whether the front place is on the never-to-the-cloud list, for the state record."""
        try:
            return self._private_front()
        except Exception:  # noqa: BLE001  an unreadable front place is not a private one
            return False

    def _place(self) -> tuple[str, str | None]:
        """Where a request is being made: the site in front, else the app. And the page's address."""
        from .plancache import place_of
        url = self._front_url()
        return place_of(url, self._bundle()), url

    def _bundle(self) -> str:
        """The bundle id of the app in front, or "" when it cannot be read."""
        try:
            return str((self.session.reader.front() or {}).get("bundle_id") or "")
        except Exception:  # noqa: BLE001
            return ""

    def _replay(self, step, lang: str, t0: float) -> bool:
        """Do again what this same request came to the last time it was asked in this place and
        app (runtime/plancache.py). True when it was done; a plan that is stale, belongs to another
        app or no longer works is forgotten and the request goes the usual way."""
        if self.plans is None or self.ex.dry_run or self._private_front() or step.is_private:
            return False
        place, _ = self._place()
        plan = self.plans.lookup(step.text, place, lang, self._bundle())
        if plan is None:
            return False
        from .session import Report
        lines = [f'open_url "{plan.url}"'] if plan.kind == "url" else list(plan.lines)
        rep = Report(lang=lang, transcript=step.text)
        rep.t0 = t0
        for number, line in enumerate(lines, start=1):
            if self.ex.stop.is_set():
                break
            res = self.ex.run(parse_line(line), None, lang)
            rep.actions.append({"line": res.action, "status": res.status, "detail": "remembered", "fallback": res.fallback,
                                "risk": res.risk, "ms": res.ms, "t": round((time.perf_counter() - t0) * 1e3 - res.ms, 1)})
            self.notify("action", line=line.split(" ")[0], status=res.status,
                        description=line_description(line, lang, res.label), app=res.app or None,
                        step=number, of=len(lines))
            if not res.ok:
                self.plans.forget(plan.request, plan.place, plan.lang, plan.app)
                if len(rep.actions) == 1 and res.status != "refused":
                    return False                  # nothing happened yet: ask as if it had never been remembered
                self.halted = f"a remembered step did not happen ({line.split(' ')[0]} -> {res.status})"
                break
            if len(lines) > 1:
                self.session.reader.pump(0.35)
        else:
            self.plans.used(plan)
            rep.finished = True
        self._note({"intent": step.intent, "words": len(step.text.split())}, "remembered", rep)
        self.brain_reports.append(rep)
        return True

    def _learn(self, step, lang: str, place: str, start_url: str | None, app: str, r) -> None:
        """Keep where a planned request ended, when it is the kind of place that stays where it
        is (the pack's remember words: a profile, an account, the settings), so that next time
        nobody has to be asked. Answers, typed text and private places are never kept. The plan
        belongs to `app`, the one the request was made in, not to whatever the steps opened."""
        if self.plans is None or step.is_private or not r.finished or getattr(r, "answer", "") \
                or getattr(r, "refused", False) or r.stopped:
            return
        if not self.router.remembers(step.text, lang):
            return                            # only a place that stays where it is: "pause the video" twice is not a plan
        happened = [a for a in r.actions if a.get("status") != "stale"]      # a stale step did nothing and was planned again
        if not happened or any(a.get("status") != DONE for a in happened):
            return
        from . import privacy
        pressed = any(str(a.get("line") or "").startswith(("press ", "open #")) for a in happened)
        if pressed and not self.router.remembers(step.text, lang):
            return                            # "the latest video" is somewhere else tomorrow
        end_url = self._front_url()
        deadline = time.monotonic() + 2.5
        while pressed and start_url and self._page(end_url) == self._page(start_url) and time.monotonic() < deadline \
                and not self.ex.stop.is_set():
            self.session.reader.pump(0.15)    # the last press is still taking the browser there
            end_url = self._front_url()
        end_app = self._bundle()
        if privacy.is_private(start_url, app or None) or privacy.is_private(end_url, end_app or None):
            return
        self.plans.learn(step.text, place, lang, happened, start_url, end_url, app)

    def _only_by_sight(self, step, snap) -> bool:
        """Whether a clause can only be worked on by seeing the screen: what is in front has no
        names in it (a surface, a window that is one picture) and the words name none of the few
        controls that do have one. The selector chooses among names, so it is not asked: on a
        drawn page it once pressed a button of the browser for "press the black cross"."""
        if self.cloud is None or snap is None or self.ex.dry_run or not look.is_enabled() or not look.is_needed(snap):
            return False
        if not getattr(self.cloud.brain, "sees_content", True):
            return False                      # a planner told only the names of controls is shown no picture
        return not self._names_a_control(step, snap)

    def _escalate(self, step, local, lang: str, t0: float, done: list, forbid: tuple, permit=None, learn: bool = True):
        """The same clause, given to the cloud planner on the screen as it is now. What the local
        brain already did stays done and is told to the planner."""
        learning = learn and self.plans is not None and not self.ex.dry_run and not local.executed
        place, start_url = self._place() if learning else ("", None)
        app = self._bundle() if learning else ""
        given = dict(history=done + local.executed, forbid=forbid, permit=permit,
                     max_rounds=int(config().get("task_rounds", 16)))
        seen = getattr(local, "seen", None)
        if seen is not None and not local.actions and not seen[1][0].changed_since(seen[1][1]):
            # The local brain read this screen a moment ago and did nothing, and the app has not
            # reported a change since before that read: the planner is given the same read. On a
            # heavy page a read is 0.7 s (measured live, a page of search results).
            given["first_snap"] = seen[0]
        drafted_kind = step.intent == "task" or (step.intent != "answer" and self._only_by_sight(step, self.pre_snap))
        if (drafted_kind and self._point_shape(step, lang) is None
                and self.submitted == 0 and not self.brain_reports):
            draft = self.drafter.take(step.text, same_but_the_verb if getattr(self, "drafted_by_sight", False) else None)
            if draft is not None and self.draft_ticket is not None and self.revision.is_current(self.draft_ticket) \
                    and self._is_pre_read_current():
                self.draft_used = True
                given.update(first_snap=draft.snap, first_plan=draft.lines())
        if step.intent not in ("task", "answer") and self._only_by_sight(step, given.get("first_snap") or self.pre_snap):
            given["sight"] = True             # one clause about what can only be seen: the short instructions
        ahead = self._seen_ahead() if "first_snap" not in given else None
        if ahead is not None:
            given.update(first_snap=ahead[0], first_picture=ahead[1])
        with self.long_running.held():
            r = self.cloud.handle(step.text, lang, t0, **given)
        if learning:
            self._learn(step, lang, place, start_url, app, r)
        if getattr(r, "answer", ""):
            self.answers.append(r.answer)
            self.notify("answer", text=r.answer, lang=lang)
        return self._merged(local, r, t0)

    @staticmethod
    def _merged(first, then, t0: float):
        """Two reports of the same clause as one: what the second brain did after the first."""
        then.t0 = t0
        then.actions = first.actions + then.actions
        then.brain_calls = first.brain_calls + then.brain_calls
        then.cloud_calls += first.cloud_calls
        then.cost_usd = round(then.cost_usd + first.cost_usd, 6)
        then.answer = then.answer or getattr(first, "answer", "")
        then.refused = bool(getattr(first, "refused", False) or getattr(then, "refused", False))
        return then

    def _recipe(self, step, lang: str, read_each_line: bool = False) -> None:
        """A task that is always done the same way (data/lang: recipes): its lines, in order, on
        this thread, each one waiting for the one before (an app is in front before a key is
        pressed in it). The gate still judges every line.

        read_each_line: read the screen before each line, and again after every line once the
        usual pause has passed, so a line this command did not build (a repeated one) is judged
        where the keys would now land, not on the screen it was first run on.
        """
        from .session import Report
        self._drain()
        self._note_sent_app()
        acts = any(not line.startswith("answer ") for line in step.recipe)
        if acts and self.submitted > 0 and not self.ex.dry_run and step.intent == "math":
            # Keys for the app an earlier clause opened ("open the calculator and add ..."):
            # they wait until it is in front, or they would go to whatever was there before.
            if self.ex.last_opened and not self.ex.wait_front(self.ex.last_opened, timeout=6.0):
                self.halted = "the app that was opened did not come to the front"
                return
            self.session.reader.pump(0.35)
        t0 = self.t_ref if self.t_ref is not None else time.perf_counter()
        rep = Report(lang=lang, transcript=step.text)
        rep.t0 = t0
        snap = self._screen() if read_each_line else None
        plan = [line for line in step.recipe if line != "@forget" and not line.startswith("answer ")]
        position = 0
        for line in step.recipe:
            if self.ex.stop.is_set() or self.halted:
                break
            if line == "@forget":                     # "that was wrong": what was last remembered or gone to from memory is dropped
                if self.plans is not None:
                    self.plans.forget_last()
                continue
            action = parse_line(line)
            if action.verb == "answer":               # what the user is told (a sum worked out here)
                rep.answer = (action.text or "").strip()
                self.answers.append(rep.answer)
                self.notify("answer", text=rep.answer, lang=lang)
                continue
            position += 1
            res = self.ex.run(action, snap, lang)
            self._pin_opened(line, res)
            rep.actions.append({"line": res.action, "status": res.status, "detail": "recipe", "fallback": res.fallback,
                                "risk": res.risk, "ms": res.ms, "t": round((time.perf_counter() - t0) * 1e3 - res.ms, 1)})
            self.notify("action", line=line.split(" ")[0], status=res.status,
                        description=line_description(line, lang, res.label), app=res.app or None,
                        step=position, of=len(plan) or None)
            if res.status == REFUSED:
                rep.refused = True
                self.refused = True
                self.halted = "the user said no"
                break
            if not res.ok:
                self.halted = f"a step of the task did not happen ({line.split(' ')[0]} -> {res.status}: {res.detail})"
                break
            if self.ex.dry_run:
                continue
            if step.intent == "math" and action.verb != "open_app":
                self.session.reader.pump(0.03)            # keys into a calculator: nothing to wait for
                continue
            self.session.reader.pump(0.6 if action.verb == "open_app" else 0.35)     # the window or the new document appears
            if read_each_line:
                snap = self._screen()                 # the screen just moved: read where the next line lands
        rep.finished = True
        self.brain_reports.append(rep)

    def _follow(self, step, lang: str) -> None:
        """After a step that went to a page of results, open its nth one: "play X" is a search
        for X and then the first result. Nothing is guessed when the results do not come."""
        if self.ex.dry_run or self.ex.stop.is_set():
            return
        why = self._settle()
        if why:
            self.halted = why
            return
        t0 = self.t_ref if self.t_ref is not None else time.perf_counter()
        r = self._nth_result(Step(step.index, step.intent, BRAIN, None, step.text, ordinal=step.follow), lang, t0)
        if r is not None:
            self.brain_reports.append(r)

    def _send_search(self, step, r, lang: str) -> None:
        """A search is not done until it is sent: when the last thing the brain did was type the
        query, press Enter. The gate judges that Enter on the screen as it is now."""
        last = r.actions[-1] if r.actions else None
        if step.intent != "search" or self.ex.dry_run or r.error or last is None:
            return
        if getattr(r, "refused", False) or getattr(r, "stopped", False):
            return
        if not (last["status"] == DONE and last["line"].startswith("type ")):
            return
        from . import axtree
        snap = axtree.capture(self.session.reader, menus=False, max_nodes=600, budget_s=0.4)
        if hasattr(self.ex, "consent"):
            # A real gate only lets the automatic Enter through with a fresh, focused search control.
            from .safety import search_focus_safe
            if not search_focus_safe(snap):
                return
        res = self.ex.run(parse_line("key enter"), snap, lang)
        r.actions.append({"line": res.action, "status": res.status, "detail": "sent the search", "fallback": None,
                          "risk": res.risk, "ms": res.ms, "label": res.label, "app": res.app,
                          "t": last["t"] + last["ms"]})
        if res.status == REFUSED:
            r.refused = True
            self.refused, self.halted = True, "the user said no"

    def _result_links(self, snap, front: str | None, n: int) -> tuple[list, bool]:
        """The results the page in front shows, in the order of the page, and whether they are
        links that leave it (a search engine's). At least `n` are wanted."""
        chrome = ("banner", "navigation", "search", "contentinfo", "complementary", "form")
        # "the first" one in view. A link that leaves the site is not one of its results: at
        # the top of a page of results it is an ad (asked for a singer's music, the first link
        # of the video site once opened an online game's page).
        # On a search engine it is the other way round: its results are the links that leave
        # it, and what stays ("only results from this site", "more like this") is its own.
        outward = site_fact(front, "result_links") == "external"
        skip = site_fact(front, "result_skip") or ()
        web = [e for e in snap.elements if e.in_web and e.kind == "link" and e.enabled and not e.offscreen
               and bool(e.leaves) == outward and not any(part in e.href for part in skip)]
        long_ = config().get("result_min_chars", 22)       # a result has a title; a filter chip has a word
        if outward:
            # A result there is shown as its address and its title, two links to one page; the
            # links under it to parts of that site, and the ones of the panel beside, are one each.
            times = {}
            for e in web:
                times[e.href] = times.get(e.href, 0) + (len(e.label) >= 8)
            twice = [e for e in web if e.href and times[e.href] >= 2]
            if len({e.href for e in twice}) >= max(n, 1):
                web, long_ = twice, 8
        kind = site_fact(front, "result_path")
        if kind and sum(1 for e in web if kind in e.href) >= max(n, 1):
            web = [e for e in web if kind in e.href]       # on a video site a result is a video, not a channel's card
        main = [e for e in web if e.region == "main"]
        pool = [e for e in main if len(e.label) >= long_]
        if main and len(pool) < max(n, 1):
            pool = [e for e in main if len(e.label) >= 8]
        if not main:
            pool = [e for e in web if e.region not in chrome and len(e.label) >= long_]
        seen, links = set(), []
        for e in pool:
            # One result, one place: a search engine shows a result's address, its title and
            # its summary as three links to the same page.
            same = e.href if outward and e.href else e.label
            if same not in seen:
                seen.add(same)
                links.append(e)
        return links, outward

    def _press_result(self, el, snap, lang: str, outward: bool):
        """Press a result. Some pages take the press and go nowhere (DuckDuckGo's results in
        Chrome, seen live): when the address has not moved after a result that leaves the page
        was pressed, the link is clicked where it is, as a hand would."""
        before = self._front_url() if el.in_web and outward else None
        res = self.ex.run(parse_line(f"press #{el.id}"), snap, lang)
        if res.status == DONE and before and el.frame and el.frame[2] > 0 and el.frame[3] > 0 and not self.ex.dry_run:
            deadline = time.monotonic() + config().get("result_press_wait_s", 0.6)
            while time.monotonic() < deadline and self._front_url() == before:
                self.session.reader.pump(0.1)
            if self._front_url() == before and not self.ex.stop.is_set() \
                    and not command_target.is_target_behind(self.session.reader):
                from . import host
                host.current().input.click(el.frame[0] + min(el.frame[2] / 2, 120.0), el.frame[1] + el.frame[3] / 2)
        return res

    def _result_report(self, step, lang: str, t0: float, res, detail: str):
        from .session import Report
        rep = Report(lang=lang, transcript=step.text)
        rep.actions.append({"line": res.action, "status": res.status, "detail": detail, "fallback": res.fallback,
                            "risk": res.risk, "ms": res.ms, "label": res.label, "app": res.app,
                            "t": round((time.perf_counter() - t0) * 1e3 - res.ms, 1)})
        rep.finished = True
        rep.t0 = t0
        if res.status == REFUSED:
            rep.refused = True
            self.refused, self.halted = True, "the user said no"      # a no ends the whole command
        self.log(f"  {res.status:8s} {res.action}   [{detail}]")
        return rep

    def _nth_result(self, step, lang: str, t0: float):
        """"The first one", "the second video": press the nth result of the page in front. Results
        are the links of the page's main region, in screen order (not the header's or the menu's)."""
        n, links, snap, outward = step.ordinal, [], None, False
        deadline = time.monotonic() + config().get("result_wait_s", 6.0)
        while not self.ex.stop.is_set():                       # a page takes seconds to show its results
            snap = self._read_fresh()
            links, outward = self._result_links(snap, self._front_url(), n)
            if len(links) >= max(n, 1) or time.monotonic() > deadline:
                break
            self.session.reader.pump(0.3)
        if not links and snap is not None:
            # Not a page: the rows of the list in front (songs, notes, files, messages).
            rows, seen = [], set()
            for e in snap.elements:
                if e.kind in ("row", "cell") and e.enabled and e.label and not e.offscreen and e.label not in seen:
                    seen.add(e.label)
                    rows.append(e)
            links = rows
        origin, destination = self._player_origin, self._player_destination
        self._player_destination = ""
        if not links or n > len(links):
            return None
        el = links[n - 1] if n > 0 else links[-1]
        if (origin and snap.binding and destination and destination != origin.url
                and snap.binding.url == destination and snap.binding.window == origin.window):
            self._player_origin = snap.binding
        res = self._press_result(el, snap, lang, outward)
        self._player_destination = el.href if res.status == DONE and el.in_web else ""
        if res.status == DONE and not el.in_web and el.kind in ("row", "cell") and step.intent in ("open", "play") \
                and el.frame and el.frame[2] > 0 and el.frame[3] > 0 \
                and not command_target.is_target_behind(self.session.reader):
            # Pressing a row selects it; opening or playing it is a double click, as with the mouse.
            from . import host
            host.current().input.click(el.frame[0] + min(el.frame[2] / 2, 120.0), el.frame[1] + el.frame[3] / 2, count=2)
        return self._result_report(step, lang, t0, res, f"result {n}: {el.label[:50]}")

    @staticmethod
    def _site_name(href: str) -> str:
        """The name a site goes by in its address: openai for https://www.openai.com/research,
        arca for https://www.arca.gob.ar."""
        import urllib.parse
        parts = [p for p in urllib.parse.urlparse(href).netloc.lower().split(":")[0].split(".") if p and p != "www"]
        while len(parts) > 1 and (len(parts[-1]) <= 3 or parts[-1] in config().get("address_endings", ())):
            parts.pop()                                        # com, ar, gob, co, org...
        return parts[-1] if parts else ""

    def _named_result(self, step, lang: str, t0: float):
        """"Open the site of X", said on a page of search results: the first result whose site is
        called X is opened, and nobody has to be asked. None when the page in front is not a
        search engine's or no result's site has a name that was said."""
        if site_fact(self._front_url(), "result_links") != "external":
            return None
        words = [w for w in re.findall(r"[^\W_]+", fold(step.text))][1:]        # without the verb
        nouns = set(self.router.pack(lang).app_words)
        said = {w for w in words if len(w) >= 4 and w not in nouns}
        said |= {a + b for a, b in zip(words, words[1:]) if len(a + b) >= 4}     # "open ai" is openai
        if not said:
            return None
        snap = self._read_fresh()
        links, outward = self._result_links(snap, self._front_url(), 1)
        el = next((e for e in links if self._site_name(e.href) in said), None)
        if el is None:
            return None
        res = self._press_result(el, snap, lang, outward)
        return self._result_report(step, lang, t0, res, f"the result of {self._site_name(el.href)}")

    def update(self, text: str, lang: str, quiet_ms: float = 0.0, last_conf: float = 1.0, fresh: bool = True) -> None:
        """A partial transcript. fresh: it is a new decode, not the last one seen again while
        the silence grows."""
        text = self._corrected(self._masked(text, lang), lang)
        if not text.strip() or self.ex.stop.is_set():
            return
        self._heard_request = True
        if negation.should_wait(text, lang) or AnswerRequest(text, lang).needs_planner():
            self._hold_negation()
            return

        steps = self.router.parse(text, lang, final=False, quiet_ms=quiet_ms, site=self.site)
        partial = localdraft.PartialTranscript(steps, text, lang, fresh, self.prev)
        self._fire(steps, lang, quiet_ms >= config().get("soft_close_ms", 160),
                   last_conf >= config().get("min_word_confidence", 0.85), fresh)
        self.local_drafts.consider(partial)
        self._maybe_draft(text, lang, quiet_ms)

    def _hold_negation(self) -> None:
        """Discard speculative work while the speaker may still correct the command."""
        self.prev.clear()
        self._last_partial = ""
        self.drafter.drop()
        self.local_drafts.reset()
        if self.fired:
            self.revision.change()

    def _draft_settings(self) -> dict:
        """data/fast.yaml: draft."""
        return config().get("draft") or {}

    def _can_draft(self) -> bool:
        """Whether a plan may be asked for while the user is still speaking, on a screen nothing of
        this utterance has changed yet. What is in front being private is asked in _maybe_draft."""
        settings = self._draft_settings()
        if self._closed or not (settings.get("enabled") or settings.get("sight")):
            return False
        if self.cloud is None or self.ex.dry_run or self.ex.stop.is_set() or self.refused:
            return False
        return not (self.pre_snap is None or self.submitted or self.fired or self.brain_reports)

    def _maybe_draft(self, text: str, lang: str, quiet_ms: float) -> None:
        """Ask the planner for a task while its last words are still being spoken, once the
        partial is settled and when its first step is the plan itself."""
        current = draft_key(text)
        settled = quiet_ms >= float(self._draft_settings().get("quiet_ms", 120)) or current == self._last_partial
        self._last_partial = current
        if not settled or not self._can_draft():
            return
        # A conversation carries a text task whole (runtime/session.py: `_conversation`), so a
        # separate draft of it would only be a second first call; a draft by sight is its own call
        # with the picture taken when speech began, and stays.
        settings = self._draft_settings()
        if config().get("planner_conversation") and not settings.get("sight"):
            return
        steps = self.router.parse(text, lang, final=True, site=self.site)
        if not steps or steps[0].status == READY or self._point_shape(steps[0], lang) is not None:
            return
        # Words that do not even start like a command are usually a sentence still being misheard:
        # asking for those spent the three calls an utterance has before its real words arrived.
        by_sight = len(steps) == 1 and steps[0].intent != "none" and self._only_by_sight(steps[0], self.pre_snap)
        drafts_by_sight = bool(by_sight and settings.get("sight"))
        text_draft = settings.get("enabled") and not config().get("planner_conversation")
        wanted = drafts_by_sight or (text_draft and self.router.is_task(steps, text, lang))
        if not wanted or self._private_front() or any(step.is_private for step in steps):
            return                 # asked last: it reads the front window, and most sentences are not tasks
        sight = self._sight
        if drafts_by_sight and (not self._is_sight_live(sight) or sight.is_claimed):
            return                 # its one picture already went to a draft: another call cannot use it
        self.drafter.max_calls = int(self._draft_settings().get("max_calls", 3))
        same = same_but_the_verb if drafts_by_sight else None
        snap = self.pre_snap
        plan = lambda: self._draft_plan(text, lang, snap, drafts_by_sight, sight)
        if self.drafter.ask(text, lang, snap, plan, same):
            self.drafted_by_sight = drafts_by_sight
            self.draft_ticket = self.revision.ticket(DRAFT_CLAUSE)
            self._spare_connection()

    def _ask_selector(self, step, lang: str) -> list:
        """The local selector's answer for one clause, decided on the screen read when speech began.
        The lock keeps it from running at the same time as the selector's own priming on its thread
        (runtime/live.py: `_prime_later`): that priming also runs on the model's backend."""
        brain = self.session.brain
        try:
            with self._selector_lock:
                if hasattr(brain, "min_confidence"):
                    brain.min_confidence = self._selector_confidence(step)
                return list(brain.plan(lang, step.text, self.pre_snap, []))
        except Exception:  # noqa: BLE001  a selector that fails is no answer, never a reason to stop listening
            return []

    def _selector_confidence(self, step) -> float:
        """How sure the selector has to be for this clause: words the rules do not even recognise
        are only acted on when it is sure, a page that is the person's own asks more of it, and
        with the cloud behind it the selector leaves what it is not sure of to the cloud."""
        private = self._private_front()
        sure = config().get("min_selector_confidence_cloud", 0.0) if self.cloud is not None or private else 0.0
        return config().get("min_selector_confidence_unknown", 0.9) if step.intent == "none" else sure

    def _clause_forbid(self, step) -> tuple:
        """(the verbs this clause may not use, how an open it names is allowed through).

        A sentence whose verb the rules do not know may press things in the app in front but never
        open an app or a page: it defaults to no action, and only an open whose app or page was
        named in the sentence acts. When the user addressed Freefall on purpose (held key, wake
        phrase) it may act, and still opens only what the sentence names."""
        if step.control:
            return ("open_app", "open_url", "open_path"), None
        if step.intent != "none":
            return (), None
        if self.deliberate:
            return ("open_app", "open_url", "open_path"), lambda action: self._named(step.text, action)
        names_an_open = lambda action: (action.verb in ("open_app", "open_url", "open_path")
                                        and self._named(step.text, action))
        return tuple(v for v in VERBS if v not in ("done", "wait", "read", "answer")), names_an_open

    def _spare_connection(self) -> None:
        """Open one more connection to the planner while a plan is being made ahead. A plan that is
        dropped for newer words leaves its connection unusable, and the call after it then opened a
        new one: its first token came after 563 ms instead of 354 ms (median of 6 each, 17 Dec 2026)."""
        warm = getattr(getattr(self.cloud, "brain", None), "warm", None)
        if warm is not None:
            threading.Thread(target=warm, name="planner-spare", daemon=True).start()

    def _supersede_draft(self, text: str) -> None:
        """A final whose words are not the ones the plan made while speaking was asked for: that
        plan answers an older revision of the request and never runs."""
        draft = self.drafter.current
        if draft is None or draft.text_key == draft_key(text):
            return
        if getattr(self, "drafted_by_sight", False) and same_but_the_verb(draft.text_key, draft_key(text)):
            return                            # the verb settled a letter away: the same request
        self.revision.change(DRAFT_CLAUSE)

    def _draft_plan(self, text: str, lang: str, snap: Snapshot, by_sight: bool = False,
                    sight: SightClaim | None = None) -> Iterator[Action]:
        """The first-round call the session would make with no history and no notes. For words that
        can only be worked on by sight, that call is the short one, with the picture taken when
        speech began."""
        if not by_sight:
            brain = self.cloud.brain
            if "notes" in inspect.signature(brain.plan).parameters:
                yield from brain.plan(lang, text, snap, [], [])
            else:
                yield from brain.plan(lang, text, snap, [])
            return

        sight = self._sight if sight is None else sight
        if not self._is_sight_live(sight) or snap is not self.pre_snap or self.ex.dry_run:
            return
        brain = self.cloud.brain
        if not getattr(brain, "sees_content", True) or sight.is_claimed:
            return
        ahead = sight.ahead
        changed = ahead is None or ahead[1] is None or ahead[1][0].changed_since(ahead[1][1])
        if changed or not self._is_sight_live(sight):
            return
        try:
            picture = ahead[0].result(timeout=_PRE_SIGHT_DRAFT_WAIT_IN_SECONDS)
        except TimeoutError:
            sight.mark_expired()
            return
        if picture is None or "system" not in inspect.signature(brain.plan).parameters:
            return
        if not self._is_sight_live(sight):
            return
        prompt = look.sight_prompt()
        if self.ex.stop.is_set() or not sight.claim(snap, picture):
            return
        if not self._is_sight_live(sight):
            return
        self._tell_looked((snap.app or {}).get("name") or "", look.is_of_a_surface(snap, picture))
        if not self._is_sight_live(sight):
            return
        yield from brain.plan(lang, text, look.alone(snap, picture), [], [picture.note()],
                              picture=picture.data_url, system=prompt)

    def _as_task(self, steps: list, text: str, lang: str) -> list:
        """When the request is a task (runtime/fast.py: is_task) and a planner can be asked, what
        the rules resolve at its start still runs at once (the app opens while the plan is made),
        and everything after it becomes one step that carries the whole request to the planner."""
        if steps and steps[0].intent == "goal" and (self.cloud is None or self.ex.dry_run or self._private_front()):
            self.halted = "this goal needs a planner and a readable, non-private page"
            return steps
        if self.cloud is None or self.ex.dry_run or not self.router.is_task(steps, text, lang) \
                or any(step.is_private for step in steps):
            return steps
        first = next(i for i, s in enumerate(steps) if s.status != READY)
        if any(s.index in self.fired and s.status != READY for s in steps[first:]):
            return steps                                  # part of it was already decided locally: carry on as it was
        return steps[:first] + [Step(steps[first].index, "task", BRAIN, None, text)]

    def _reconcile(self, steps) -> list[str]:
        """Compare what was acted on with the final transcript. Returns the misfires.

        A rule's action that the final words no longer lead to has already happened. If nothing
        else was done after it, its clause is released so the corrected one runs now; if later
        clauses were already acted on, they were built on the wrong step and the rest of the
        command is not run. A clause the brain acted on is not run twice; one it did nothing
        for is released like a rule's."""
        final = {s.index: (s.line if s.status == READY else "@brain") for s in steps}
        words = {s.index: fold(s.text).split() for s in steps}
        repeats = {s.index for s in steps if s.repeat}     # never fired before the final: it ran once at most
        misfires = []
        for i in sorted(self.fired):
            line = self.fired[i]
            changed = final.get(i) != line or (line == "@brain" and words.get(i) != fold(self.fired_text[i]).split())
            changed = changed or i in repeats
            if not changed:
                continue
            misfires.append(line if line != "@brain" else f"@brain {self.fired_text[i]}")
            undone = line != "@brain" or not self.acted.get(i, False)     # a brain clause that did nothing can run again
            if undone and i == max(self.fired) and i in final:
                del self.fired[i]                                 # the corrected clause runs in its place
                self.revision.change(i)
            else:
                self.halted = "the words changed after part of the command had been carried out"
                self.revision.change()
            break
        return misfires

    def finish(self, text: str, lang: str, t_end: float | None = None) -> LiveReport:
        """Run a completed command and count its outcome once across all return paths."""
        report = self._finish(text, lang, t_end)
        if self.measurement is not None and text.strip():
            self.measurement.finish(report, self.ex.stop.is_set())
        return report

    def _finish(self, text: str, lang: str, t_end: float | None) -> LiveReport:
        text = self._corrected(self._masked(text, lang), lang)
        t_end = time.perf_counter() if t_end is None else t_end
        self.t_ref = t_end
        rep = LiveReport(lang=lang, transcript=text)

        try:
            if self._lesson_allowed:
                front = self.session.reader.front() or {}
                rep.private = not self._lesson_context(front, self._front_url())
        except Exception:  # noqa: BLE001  a front place that cannot be read is not a place to keep a lesson
            rep.private = True

        if self._reply(text, lang, rep):
            self.activity.clear()
            self._button_document = None
            self.notify("state", value="idle")
            self._drop_drafts()
            return rep
        held = negation.guard(text, lang)
        text = held.corrected or text
        if not held.holds and self._taught(text, lang, rep):
            self.activity.clear()
            self._button_document = None
            self.notify("state", value="idle")
            self._drop_drafts()
            return rep
        again = self._repeat(text, lang)
        silenced = again is not None and not again            # "again", with nothing that may be repeated
        protected = AnswerRequest(text, lang).needs_planner()
        if protected:
            steps = [Step(0, "answer", BRAIN, None, text)]
        else:
            steps = again if again is not None else self.router.parse(text, lang, final=True, site=self.site)

        feedback = len(steps) == 1 and steps[0].intent == "recipe" and "@forget" in steps[0].recipe
        if not feedback and self._negated(held, rep):
            return rep

        if len(steps) != 1 or not steps[0].control or steps[0].control.target is not Target.PREVIOUS:
            self.activity.clear()
            self._button_document = None
        rep.misfires = self._reconcile(steps)
        self._supersede_draft(text)
        if not protected:
            steps = self._as_task(steps, text, lang)
        self._fire(steps, lang, True, final=True)
        self._drain()
        complete = all(s.index in self.fired for s in steps)   # every clause of the request was reached
        for line, status, detail, risk, t0, t1 in self.results:
            rep.actions.append({"line": line, "status": status, "detail": detail, "risk": risk, "source": "fast",
                                "t": round((t0 - t_end) * 1e3, 1), "t_done": round((t1 - t_end) * 1e3, 1)})
        rep.fast_actions = len(rep.actions)
        # nothing the rules can even split (and "again" with nothing to repeat says nothing)
        if not steps and text.strip() and not silenced and not self.ex.stop.is_set():
            self._hold()
            self._brain_clause(Step(0, "none", BRAIN, None, text), lang)
        for r in self.brain_reports:
            rep.used_brain = True
            shift = (getattr(r, "t0", t_end) - t_end) * 1e3      # the session timed it from its own start
            total = len(r.actions) if getattr(r, "finished", False) else None
            for number, a in enumerate(r.actions, start=1):
                t_abs = round(a["t"] + shift, 1)
                rep.actions.append({"line": a["line"], "status": a["status"], "detail": a["detail"],
                                    "risk": a.get("risk"), "source": "brain",
                                    "description": line_description(a["line"], rep.lang, a.get("label") or ""),
                                    "app": a.get("app") or None,
                                    "step": number if total else None, "of": total,
                                    "t": t_abs, "t_done": round(t_abs + a["ms"], 1)})
            rep.brain_calls += r.brain_calls
            rep.cloud_calls += r.cloud_calls
            rep.cost_usd = round(rep.cost_usd + r.cost_usd, 6)
            rep.error = rep.error or r.error
        rep.error = rep.error or self.halted
        rep.answer = " ".join(self.answers)
        rep.finished = True
        rep.local_drafted = self.local_drafted
        rep.refused = bool(self.refused or any(getattr(r, "refused", False) for r in self.brain_reports))
        if not rep.used_brain:
            self._ensure_front()
        self._release()
        self._count_uses(lang)
        from .session import public_action_line
        for a in rep.actions:
            if a["source"] == "brain":
                self.notify("action", line=public_action_line(a["line"]), status=a["status"],
                            description=a.get("description"), app=a.get("app"),
                            step=a.get("step"), of=a.get("of"))
        if rep.error:
            self.notify("error", message=rep.error)
        self.notify("state", value="idle")
        ran = [a for a in rep.actions if a["status"] == DONE and a["source"] != "memory"]
        if ran:
            rep.ms_first_action = min(a["t"] for a in ran)
            rep.ms_done = max(a["t_done"] for a in ran)
        self._remember_run(rep, complete)
        self._drop_drafts()
        return rep

    def _drop_drafts(self) -> None:
        """Keep this utterance's count for the report and abandon what is still streaming."""
        self.draft_calls = self.drafter.calls
        self.drafter.drop()

    def _screen(self):
        """The front app's accessibility tree, for a line the rules did not build."""
        return self._read_front(menus=False)

    def _read_fresh(self) -> Snapshot:
        """The app in front, read now and never given again from a kept read: a row or a frame is
        acted on, and a list that scrolled, or a window that moved, says nothing the watch hears."""
        from . import axtree
        return axtree.capture(self.session.reader, menus=False)

    def _read_front(self, menus: bool) -> Snapshot:
        """The app in front; while its watch is listening, its last read is given again when
        nothing can have changed since (runtime/reuse.py), at no cost."""
        from . import axtree, reuse
        reads = getattr(self.session, "watches", None)
        if reads is None or self._heard_front() is None:
            return axtree.capture(self.session.reader, menus=menus)

        return reuse.capture(self.session.reader, reads, menus)

    def _reply(self, text: str, lang: str, rep: LiveReport) -> bool:
        """"¿me escuchás?", "what time is it", "borrá los dibujos": a short reply with no model.

        The whole request has to be one of the pack's phrases: a phrase inside a longer request is
        left to the usual cascade ("hola, abrí Safari" opens Safari). Only the final transcript
        reaches here, so nothing is shown while the user is still speaking.
        """
        line = marks.reply_line(text, lang)
        if line is None:
            return False

        rep.finished = True
        self.last_run = None                       # a note is not carried out again by "again"
        if self.ex.stop.is_set():
            return True

        res = self.ex.run(parse_line(line), None, lang)
        rep.actions.append({"line": line, "status": res.status, "detail": res.detail, "risk": res.risk,
                            "source": "fast", "t": 0.0, "t_done": round(res.ms, 1)})
        rep.fast_actions = 1
        self.notify("action", line=line.split(" ")[0], status=res.status)
        if not res.ok:
            rep.error = res.detail or f"the reply could not be shown ({res.status})"
        return True

    def _repeat(self, text: str, lang: str) -> list[Step] | None:
        """The steps that run the last request again, for a request that asks for it.

        Returns:
            A step carrying the last request's lines; [] when the request asks for it but there is
            nothing that may be repeated (no last request, one too old, one that did not run whole,
            one that failed, was stopped, was refused, was a misfire or needed a confirmation); None
            when it is not such a request, or when the last one names an element (#N), or ran in
            another app than the one in front now, or has a line outside the repeatable list, so it
            cannot be repeated where it is; the words then go on to the normal cascade.
        """
        recognizes = getattr(self.router, "is_repeat", None)
        if recognizes is None or not recognizes(text, lang):
            return None
        run = self.last_run
        if run is None or time.monotonic() - run.at > REPEAT_MAX_AGE_S:
            return []
        if not run.clean or not run.lines:
            return []
        if run.has_ids:
            return None
        if not self._same_front_app(run.bundle_id):
            return None                    # another app is in front: the words are decided as any other
        if any(not _is_repeatable(line) for line in run.lines):
            return None                    # a line outside the repeatable list: the normal cascade decides
        return [Step(0, "repeat", READY, None, text, recipe=run.lines)]

    def _same_front_app(self, bundle_id: str) -> bool:
        """Whether the app the remembered request ran in is the one in front now. No bundle id at
        all is not the same app: an unknown screen is never repeated on."""
        if not bundle_id:
            return False
        try:
            front = (self.session.reader.front() or {}).get("bundle_id", "")
        except Exception:  # noqa: BLE001  an unreadable front app is not the remembered one
            return False
        return front == bundle_id

    def _remember_run(self, rep: LiveReport, complete: bool) -> None:
        """Keep the lines of the request that just finished, in the order they ran, and whether they
        may be run again: only a request that ran whole, all of it done, nothing the gate was asked
        about, nothing that carried a risk and no line that names an element, whose id means
        something else on another screen."""
        every_clause_did_something = complete and all(
            self.acted.get(i, True) for i in self.fired if self.fired.get(i) == "@brain")
        clean = every_clause_did_something and not self.risky and not rep.error and not rep.refused and not rep.misfires
        if self.ex.stop.is_set():
            clean = False
        lines: list[str] = []
        has_ids = False
        for action in sorted(rep.actions, key=lambda a: a.get("t", 0.0)):
            status = action.get("status")
            if status in ("noop", "skipped"):
                continue
            if status != DONE:
                clean = False
                continue
            line = str(action.get("line") or "")
            if not line:
                continue
            if action.get("risk"):
                clean = False
            parsed = parse_line(line)
            if parsed is not None and parsed.target is not None:
                has_ids = True
            lines.append(line)
        self.last_run = _Run(tuple(lines), time.monotonic(), has_ids, clean,
                             self.sent_bundle_id or "")

    def _front_bundle_id(self) -> str:
        """The bundle id of the app in front, or "" when it cannot be read."""
        try:
            return str((self.session.reader.front() or {}).get("bundle_id") or "")
        except Exception:  # noqa: BLE001  no front app means no app to remember
            return ""

    def _count_uses(self, lang: str) -> None:
        """A taught name counts as used once per command, and only when its action happened."""
        if self.memory is None or self.ex.dry_run:
            return
        done = {line for line, status, *_ in self.results if status == DONE}
        for i, name in self.remembered.items():
            if self.fired.get(i) in done:
                try:
                    self.memory.note_use(name, self.router.language(self.fired_text[i], lang))
                except OSError as e:
                    self.notify("error", message=f"the memory could not be saved: {e}")

    def _taught(self, text: str, lang: str, rep: LiveReport) -> bool:
        """"Cuando digo calendario abrí Google Calendar", "olvidate de calendario": a sentence that
        teaches or un-teaches a name is remembered, not executed. A dry run remembers nothing."""
        if self.memory is None or self.fired:
            return False
        from . import memory as M
        code = self.router.language(text, lang)
        name = M.parse_forget(text, code)
        teaches = name is None and M.parse_teach(text, code) is not None
        if name is None and not teaches:
            return False
        try:
            if self.ex.dry_run:
                line, status = (f'forget "{name}"' if name is not None else "remember"), "dry_run"
            elif name is not None:
                line, status = f'forget "{name}"', DONE if self.memory.forget(name, code) else "failed"
            else:
                target = self.memory.teach(text, code, self.router.resolve)
                if target is None:
                    return False                                  # it names nothing we can open: not a lesson
                line, status = "remember: " + target, DONE
        except OSError as e:
            line, status = "remember", "failed"
            self.notify("error", message=f"the memory could not be saved: {e}")
        rep.actions.append({"line": line, "status": status, "detail": "memory", "source": "memory", "t": 0.0, "t_done": 0.0})
        rep.finished = True
        from .session import public_action_line
        self.notify("action", line=public_action_line(line), status=status)
        return True

    def _negated(self, held: negation.Guard, rep: LiveReport) -> bool:
        """Stop pending actions and clarify what already happened."""
        if not held.holds:
            return False

        self._hold_negation()
        self._drain()
        answer = held.reply
        if any(action.status == DONE for action in self.results) or any(self.acted.values()):
            self.halted = "the request was negated after part of it had been carried out"
            answer = negation.partial_reply(rep.lang)
            self.notify("error", message=self.halted)

        self.answers.append(answer)
        self.notify("answer", text=answer, lang=rep.lang)

        rep.answer, rep.error, rep.finished = answer, self.halted, True
        self.activity.clear()
        self._release()
        self._drop_drafts()
        self.notify("state", value="idle")

        return True

    def _ensure_front(self) -> None:
        """Two launches fired back to back can leave the app behind the previous one: when the last
        thing opened was an app, check that it came to the front and ask again once if not."""
        last = next((line for line in reversed(list(self.fired.values()))), "")
        if (not last.startswith("open_app") or not self.ex.last_opened or self.ex.dry_run
                or self.ex.stop.is_set() or self.halted or self.refused):
            return
        if not self.ex.wait_front(self.ex.last_opened, timeout=1.5) and not self.ex.stop.is_set():
            import subprocess
            subprocess.run(["/usr/bin/open", "-a", self.ex.last_opened], capture_output=True, timeout=30)


def _level_meter(factory):
    """The meter's floor and ceiling from data/stt.yaml, or the measured defaults."""
    try:
        from transcription import config
        section = config().get("level") or {}
        return factory(float(section.get("floor", 0.004)), float(section.get("ceiling", 0.2)))
    except (OSError, TypeError, ValueError):
        return factory()


def _prefer_screen_words(stream, snapshot: Snapshot | None, limits: screenwords.ScreenWordLimits) -> None:
    """Hand the labels of the window in front to the speech model, for this utterance only.
    Backends that cannot favour words have no `prefer`."""
    prefer = getattr(stream, "prefer", None)
    if prefer is None or snapshot is None:
        return

    prefer(screenwords.screen_words(snapshot, limits))


def _finish_into(finished: Future, finish: Callable[[], LiveReport]) -> None:
    """Run a command's finish on a thread of its own, keeping its report, or what it raised, for
    the listening thread, which goes on reading the audio meanwhile."""
    try:
        finished.set_result(finish())
    except BaseException as error:  # noqa: BLE001  raised again on the listening thread, as if finish had run there
        finished.set_exception(error)


def listen(source, backend, live: LiveCommand, default_lang: str, on_partial=None, once: bool = False, activation=None,
           second=None, should_stop=None, endpointer_factory: Callable[[], object] | None = None):
    """Yield a LiveReport per utterance heard on `source` that was meant for the agent. Every
    utterance that was acted on is finished, even when its last decode came back empty, failed
    or was interrupted; one that produced no command cancels and drains what it had started.

    activation (runtime.activation.Activation) says what "meant for the agent" is:
    - hold: the audio between the key going down and coming up is the command. The release ends
      it at once, with no wait for silence; a pause while the key is held does not.
    - wake: every sentence is transcribed, and only one that starts with the wake phrase is a
      command (the phrase is removed). Until the phrase is heard nothing is shown or prepared.
    - always, or None: every sentence is a command.

    second (stt.second.SecondOpinion): when nothing was acted on and the rules find no verb they
    know in the final transcript, the sentence's audio is heard again by a per-language model.

    While a command is carried out the source is still read. What is read then is kept and heard
    once the command ends, in order, as if it had been read then; but while the command is in a
    long phase (live.long_running) it is only heard for a spoken stop, and then dropped.

    endpointer_factory makes the utterance endpointer; tests pass a scripted one, the real
    Endpointer is the default."""
    from .audio import SR, Endpointer, LevelMeter, capture_time, stream_origin, unstamped
    from collections import deque
    hold = activation is not None and activation.mode == "hold"
    meant = (lambda text, lang: activation.text(text, lang)) if activation is not None else (lambda text, lang: text)
    ep = (endpointer_factory or Endpointer)()
    meter = _level_meter(LevelMeter)
    measurement = getattr(live, "measurement", None)
    decoding = nullcontext()
    stream = None
    last = None
    accepted = False                      # this utterance is for the agent: the command has been started
    active = False                        # an utterance is open (a key was pressed, or speech began)
    voiced = None                         # when the last voiced chunk of this utterance arrived
    pre: deque = deque(maxlen=4)          # audio just before speech was detected: the first sounds of the command
    audio: list = []
    last_raw_text, last_raw_lang = "", default_lang   # last non-empty decode, in case the final one is blank
    stream_error = ""
    screen_limits = screenwords.configured_limits()
    chunks = iter(source)
    held_back: deque = deque()            # (capture time, samples, key down) read while a command ran
    source_ended = False
    source_failure: BaseException | None = None

    def read(raw) -> tuple:
        """One chunk off the source: when it was captured, its samples, and in hold mode whether
        the key was down when it was read."""
        return capture_time(raw), unstamped(raw), (activation.open if hold else None)

    def heard_in_order():
        """The chunks to hear, in the order they were read: first those read while a command ran,
        then what the source raised meanwhile, then the source itself."""
        nonlocal source_failure
        while True:
            while held_back:
                yield held_back.popleft()
            if source_failure is not None:
                failure, source_failure = source_failure, None
                raise failure
            if source_ended:
                return
            try:
                raw = next(chunks)
            except StopIteration:
                return
            yield read(raw)

    def finish_while_listening(command: str, lang: str, t_end):
        """live.finish on a thread of its own, while this thread goes on reading the source: what is
        read is kept for after the command, or heard for a stop in a long phase. start() and
        update() are only called from the loop below, never while this runs."""
        nonlocal source_ended, source_failure
        finished: Future = Future()
        threading.Thread(target=_finish_into, args=(finished, functools.partial(live.finish, command, lang, t_end)),
                         name="command", daemon=True).start()
        stop_listener = StopListener(backend, live.long_running, live.ex.stop)
        while not finished.done():
            try:
                raw = next(chunks)
            except StopIteration:
                source_ended = True
                break
            except BaseException as failure:  # noqa: BLE001  raised once the command has ended, where it was read
                source_failure = failure
                if not isinstance(failure, Exception):
                    live.ex.stop.set()            # the process is being interrupted: the command ends now
                break
            heard = read(raw)
            if not stop_listener.hear(heard[1], heard[2]):
                held_back.append(heard)
        return finished.result()

    def accept() -> None:
        nonlocal active
        if should_stop is not None and should_stop():
            return                        # the service is stopping: a new utterance must not clear its stop
        active = True
        live.start()
        live.ex.stop.clear()
        live.speech_started()
        if stream is not None:
            _prefer_screen_words(stream, live.pre_snap, screen_limits)

    def close_utterance(error: str = "", finish=None):
        """Finish the open utterance with what was heard, or cancel and drain it when there was no
        command. Returns its report, if any, and always leaves no job running for the next one.
        finish: how the command is finished, live.finish on this thread when not given."""
        nonlocal stream, last, accepted, active, pressed, last_raw_text, last_raw_lang
        if stream is None and not accepted and not active:
            return None
        text, lang, u = "", "", None
        if stream is not None:
            try:
                with decoding:
                    u = stream.finish()
            except Exception as exc:  # noqa: BLE001  a failed final decode still ends the utterance
                error = error or f"{type(exc).__name__}: {exc}"
            stream = None
            if hold:
                ep.reset()
                pressed = False
            if u is not None:
                live.pointing.hear(u)
                text, lang = (getattr(u, "text", "") or "").strip(), (getattr(u, "lang", "") or "")
        if not text and (live.fired or live.submitted) and last_raw_text:
            # Acted on a partial: the command still has to be closed with the words that started it.
            text, lang = last_raw_text, last_raw_lang
        lang = lang or default_lang
        if second is not None and text and not live.fired:
            better = second.better(audio, text, lang)
            if better is not None:
                text, lang = better
        command = meant(text, lang) if text else None
        typing = hold and activation is not None and activation.cancelled and not live.fired   # a shortcut, not a request
        if command is not None and not accepted and not typing:
            accepted = True
            accept()
        report = None
        if accepted and command and not typing:
            if measurement is not None and isinstance(decoding, SpeechTiming):
                measurement.model(decoding.event(sum(map(len, audio)) / SR, bool(error)))
            try:
                report = (finish or live.finish)(command, lang, voiced or ep.speech_end_time)
            except Exception as exc:  # noqa: BLE001  finish must not leave the worker or inputs behind
                error = error or f"{type(exc).__name__}: {exc}"
                live.cancel()
            if report is not None and error:
                report.error = report.error or error
        elif accepted:
            live.cancel()
        if error:
            live.notify("error", message=error)
        live.pointing.end()
        accepted, active, last = False, False, None
        last_raw_text, last_raw_lang = "", default_lang
        return report

    pressed = False                       # hold mode: the key is down and the command has been prepared

    try:
        for captured_at, chunk, is_open in heard_in_order():
            ev = ep.feed(chunk)
            if active or pressed:
                live.notify("level", value=meter.level(chunk))
            if hold:
                # The key says whose the sentence is and when it ends; the sound detector only says
                # when the first sound comes (silence is not sent to the speech model, which makes up
                # words for it) and measures the pauses.
                if is_open and not pressed:
                    pressed = True
                    accept()                      # read the screen while the user draws breath
                elif not is_open and pressed and stream is None:
                    pressed = False               # pressed and let go without a word
                    if active:
                        live.cancel()
                        active = False
                    else:
                        live.notify("state", value="idle")
                if stream is None:
                    ev = "start" if is_open and (ev == "start" or getattr(ep, "in_speech", False)) else None
                else:
                    ev = None if is_open else "end"
            elif stream is not None and ev == "start":
                ev = None
            if stream is None and ev != "start":
                pre.append(chunk)
                continue
            if ev == "start":
                stream, last, voiced = backend.stream(), None, None
                if measurement is not None:
                    decoding = SpeechTiming(getattr(backend, "name", ""))
                # The pointer is read from the first sound of a sentence until the sentence is
                # closed, never at any other time, and close_utterance forgets all of it. Its words
                # are placed from when the stream's first audio was captured: this thread can be
                # behind the microphone, and the chunks wait in its queue meanwhile.
                live.pointing.begin(stream_origin(captured_at, [*pre, chunk]))
                stream_error, last_raw_text, last_raw_lang = "", "", default_lang
                audio = list(pre)                     # this sentence's audio, kept until it ends, for a second hearing
                accepted = hold or activation is None or activation.mode != "wake"
                if accepted and not hold:
                    accept()
                if hold:
                    _prefer_screen_words(stream, live.pre_snap, screen_limits)   # the screen was read when the key went down
                with decoding:
                    for old in pre:
                        stream.feed(old)
                pre.clear()
            voiced = ep.speech_end_time or voiced
            audio.append(chunk)
            fresh = False
            try:
                with decoding:
                    updates = stream.feed(chunk)
            except Exception as exc:  # noqa: BLE001  a broken decode ends the utterance instead of the listener
                stream_error = f"{type(exc).__name__}: {exc}"
                updates, ev = (), "end"
            for u in updates:
                last, fresh = u, True
            if fresh:
                live.pointing.hear(last)
            if last is not None and ev != "end":
                lang = last.lang or default_lang
                text = meant(last.text, lang)
                if (last.text or "").strip():
                    last_raw_text, last_raw_lang = last.text.strip(), lang
                if text is not None and not accepted:
                    accepted = True               # the wake phrase was heard: from here on it is a command
                    accept()
                if accepted:
                    if fresh and on_partial:
                        on_partial(last)
                    live.update(text or "", lang, ep.quiet_ms, last.words[-1][1] if last.words else 1.0, fresh)
                    if not hold and live.should_close(text or "", lang, ep.quiet_ms):
                        ev = ep.close()
            if ev == "end":
                report = close_utterance(stream_error, finish_while_listening)
                stream_error = ""
                if report is not None:
                    yield report
                if once:
                    return
    except GeneratorExit:
        close_utterance("the listener was closed mid-utterance")
        raise
    except BaseException:
        close_utterance("the audio source failed mid-utterance")
        raise
    else:
        if stream is not None or accepted or active:
            report = close_utterance("the audio source ended before the utterance did")
            if report is not None:
                yield report
