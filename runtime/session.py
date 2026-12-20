from __future__ import annotations

import inspect
import os
import re
import time
from collections.abc import Callable
from dataclasses import replace

from . import axtree, dictated, historyprivacy, longtask, look as looking, me, replanwait, roundpicture, settling, vision
from . import environment, preferences, privacy, researchnote
from .noteproof import NoteProof
from .appnotes import select, store

from . import target as command_target
from .privatelog import MAX_LOG_BYTES as MAX_LOG_BYTES
from .privatelog import append_jsonl as append_jsonl
from .actions import Action, TREE_CHANGING
from .answerrequest import AnswerRequest, TurnEvidence
from .chain import STALE_CHAIN, can_chain, can_chain_points, ends_for_closed_window, repeat_key
from .escalation import Escalation, ResearchRecovery, can_escalate
from .executor import DONE, REFUSED, STALE, STOPPED, Executor
from .intelligence.catalog import FAST, THINKING
from .intelligence.feedback import ResearchResult
from .judging.completion import Completion
from .judging.evidence import EvidenceRequest
from .judging.hooks import JudgedSession, early_for
from .judging.staleness import Change
from .picturebudget import PictureBudget
from .picturescreen import PictureScreen
from .planner import BrainError, ChatBrain
from .pointfresh import PointLine, revive_point_line
from .progress.goals import Outcome, parse_goal
from .progress.reading import Recognizer, read_goal_text
from .progress.tracker import Progress, UNVERIFIED
from .progress.traversal import Traversal
from .revision import STALE_READ, SUPERSEDED, Reply, Revision, is_same_element, is_stale
from .rows import is_forward_scroll
from .session_policy import log_fields
from .session_policy import keep_words as keep_words
from .session_policy import public_action_line as public_action_line
from .session_policy import recognize_lines as recognize_lines
from .session_policy import redact_line as redact_line
from .session_policy import should_read_pixels as should_read_pixels
from .session_policy import still_applies as still_applies
from .session_policy import takes_conversation as _takes_conversation
from .session_types import FrontContext as FrontContext, Report
from .sessionfront import SessionFront

LOG = os.path.join(environment.variable("LOGS") or os.path.join(axtree.ROOT, "logs"), "session.jsonl")
SUPERSEDED_LINE = ("skipped", SUPERSEDED)
STALE_LINE = (STALE, STALE_READ)
MAX_RESEARCH_REJECTIONS = 3
UNMASKED_SECRET_ERROR = "the request carried an unmasked secret"


def _waits() -> dict:
    """data/fast.yaml: waits."""
    from .fast import config
    return config().get("waits") or {}


_WATCHES: list = []


def watches() -> object | None:
    """The process's one set of app watches (runtime/screencache.py), made on first use."""
    if not _WATCHES:
        made = None
        if _waits().get("events", True):
            try:
                from .screencache import ScreenCache
                made = ScreenCache()
            except Exception:  # noqa: BLE001
                made = None
        _WATCHES.append(made)
    return _WATCHES[0]


def _app_notes() -> list:
    """The stored app notes, or none when the file cannot be read safely."""
    try:
        return store.load()
    except OSError:
        return []


class Session(SessionFront, JudgedSession):
    recognize: Recognizer = staticmethod(recognize_lines)
    monotonic = staticmethod(time.monotonic)
    max_chain = 12           # lines of one reply run in a row on a screen that stays the same
    chain_settle_s = 0.08    # what an action is given to start showing its effect
    chain_poll_s = 0.08      # between two reads of a screen that is still moving
    chain_confirm_s = 0.15   # before believing that an action changed nothing
    max_pictures = longtask.MOST_PICTURES
    max_steps = longtask.MOST_STEPS
    picture_request: looking.PictureRequest | None = None
    _take_picture: Callable[[axtree.Snapshot], looking.Picture | None] | None = None
    revision: Revision | None = None     # the request's words (runtime/live.py): a line for older words never runs
    on_picture: Callable[[str, bool], None] | None = None   # (app, is a surface): a picture is about to go to the planner
    on_checking: Callable[[bool], None] | None = None       # a judge request for this task is in flight
    _is_checking = False

    def __init__(self, brain, executor: Executor, reader, max_rounds: int = 6, settle_s: float = 0.35,
                 log=print, *, watch_factory: Callable[[], object | None] | None = None):
        """Store the collaborators; watch_factory builds the app watches, or runtime watches by default."""
        self.brain, self.ex, self.reader = brain, executor, reader
        self.max_rounds, self.settle_s, self.log = max_rounds, settle_s, log
        self.generation = 0      # one more for every read of the screen and every action that changes it
        self._settle_seconds: list[float] = []   # how long each wait after an action took, for the report
        make_watches = watches if watch_factory is None else watch_factory
        self.watches = None if getattr(executor, "dry_run", False) else make_watches()

    def handle(self, transcript: str, lang: str, t0: float | None = None, history: list[str] | None = None,
               first_snap=None, forbid: tuple = (), look: bool = False, permit=None,
               max_rounds: int | longtask.AutomaticTurns | None = None,
               first_plan=None, sight: bool = False, first_picture=None,
               browser_command: bool = False, traversal: Traversal | None = None) -> Report:
        """Run with a fixed planner limit or an adaptive allowance for progress."""
        t_start = time.perf_counter()
        cloud = bool(getattr(self.brain, "cloud", False))
        if traversal and (cloud or self.ex.dry_run or first_snap is not None or first_plan is not None):
            raise ValueError("local traversal requires a fresh local session")
        rep = Report(lang=lang, transcript=transcript)
        self._settle_seconds = []
        if cloud:
            try:
                masked, secrets = me.mask_secrets(transcript, lang)
            except Exception:  # noqa: BLE001  fail closed when masking is unavailable
                masked, secrets = "", [""]
            if any(not re.fullmatch(r"\{secret\.\d+\}", value) for value in secrets):
                rep.transcript, rep.stopped = masked, True
                rep.note = rep.error = UNMASKED_SECRET_ERROR
                rep.ms_total = round((time.perf_counter() - t_start) * 1e3, 1)
                self._write(rep)
                return rep
        single_action = bool(getattr(self.brain, "single_action", False))
        if single_action:
            first_plan = first_picture = None
        blind = cloud and browser_command
        navigated = False
        if blind:
            first_snap = first_plan = first_picture = history = None
        if first_plan is not None and first_snap is None:
            raise ValueError("first_plan needs the snapshot it was planned for")
        t0 = t_start if t0 is None else t0
        research = None
        if cloud and not self.ex.dry_run and researchnote.matches_request(transcript, lang):
            research = researchnote.ResearchNote(lang, transcript)
        proof = None
        request = AnswerRequest(transcript, lang)
        read_results: list[str] = []
        requested_evidence = False
        history = list(history or [])
        previous = None                    # what the last action run here did on what it touched
        notes: list[str] = []              # what the brain asked to know: the text of a page, what a copy took
        takes_notes = "notes" in inspect.signature(self.brain.plan).parameters
        app_notes = _app_notes() if takes_notes and not blind and not self.ex.dry_run else []
        pending_plan = None if research else first_plan
        ticket = self.revision.ticket() if self.revision is not None else None
        takes_picture = not single_action and "picture" in inspect.signature(self.brain.plan).parameters
        sees = bool(getattr(self.brain, "sees_content", True))     # told only the names of controls: it is shown no window either
        controls = cloud and not sees
        if research and controls:
            rep.error = research.failure()
            rep.ms_total = round((time.perf_counter() - t_start) * 1e3, 1)
            self._write(rep)
            return rep
        projection = historyprivacy.PlannerHistory(history, controls=controls)
        private_history_before = 0
        previous_was_private = False
        asked_to_look = cannot_see = by_sight = False
        pressed = None                     # the control the last step pressed: a read waits while it is shown as busy
        automatic = isinstance(max_rounds, longtask.AutomaticTurns)
        if hasattr(self.brain, "tier"):
            self.brain.tier = THINKING if automatic else FAST
        turns = max_rounds.initial if automatic else max_rounds
        budget = self._budget(self.max_rounds if turns is None else turns)
        pictures = self.picture_request
        replay_picture = None
        if cloud and takes_picture and sees and not self.ex.dry_run and pictures is None:
            if first_picture is None and not isinstance(self.brain, ChatBrain):
                replay_picture = self._take_picture
            screen = PictureScreen(self.reader, self._picture_enabled if replay_picture else looking.is_enabled)
            pictures = looking.PictureRequest(screen, PictureBudget(budget.pictures))
        progress = None
        if traversal:
            progress = Progress(rep, history, traversal.goal)
        elif cloud and not self.ex.dry_run and research is None:
            progress = Progress(rep, history, parse_goal(transcript, lang))
        escalation = Escalation(self.brain) if progress is not None and can_escalate(self.brain) else None
        recovery = ResearchRecovery(self.brain) if research is not None and can_escalate(self.brain) else None
        rounds = 0
        research_rejections = 0
        research_public_invalid_only = True
        research_exhausted = False
        research_touched_private = False
        replan_wait = replanwait.ReplanWait(self.settle_s, _waits() if cloud else {}, clock=self.monotonic)
        conversation = self._conversation(cloud and not blind)
        wants_early = False
        try:
            while rounds < budget.rounds or proof is not None or (progress and progress.awaiting_effect):
                rounds += 1
                acted = False
                round_wait = replanwait.RoundState()
                rejections_before = research_rejections
                if self.ex.stop.is_set():
                    rep.stopped = True
                    break
                if budget.is_spent(time.perf_counter() - t_start, rep.cost_usd):
                    rep.note = rep.error = budget.spent_note(time.perf_counter() - t_start, rep.cost_usd)
                    break
                if ends_for_closed_window(rep):
                    break
                if blind:
                    try:
                        app = self.reader.front() or {}
                        bundle = app.get("bundle_id")
                        context = self._front_context(bundle, True)
                    except (AttributeError, OSError, RuntimeError, TypeError, ValueError):
                        bundle = None
                    if (not bundle or not preferences.browser_commands()
                            or privacy.is_private(context.url, bundle)
                            or not navigated and not self._is_browser(bundle)):
                        rep.stopped, rep.error = True, "Browser command unavailable"
                        break
                    if navigated and not context.is_private:
                        blind = False
                early = first_snap is not None           # this round works on what was read while the user spoke
                if blind:
                    snap = axtree.Snapshot(app={})
                elif first_snap is not None:
                    snap, rep.seen = first_snap, None     # read by someone else, some time ago: not vouched for
                else:
                    fresh_read = traversal or (progress and progress.needs_fresh_read)
                    heard = None if fresh_read else self._listen(None, front=True)
                    snap = self._once_it_answers(self._read_front(traversal or heard), pressed)
                    pressed = None
                    rep.seen = (snap, heard) if heard is not None else None
                first_snap = None
                self.generation += 1
                if ends_for_closed_window(rep):
                    break                            # what was read is the user's app, never the planner's to see
                if "cannot complete" in str((snap.stats.get("window") or {}).get("error") or ""):
                    # Retry a busy window once instead of consuming the whole task budget.
                    self.reader.pump(0.6)
                    snap = self._read_front(traversal) if traversal else axtree.capture(self.reader)
                    first_picture = None
                    pending_plan = None     # a plan made for a read that did not answer does not run
                    self.generation += 1
                    if "cannot complete" in str((snap.stats.get("window") or {}).get("error") or ""):
                        rep.note = rep.error = "the app in front is not answering"
                        break
                may_show = (cloud and not blind and not research and takes_picture and sees and not self.ex.dry_run and pictures is not None
                            and (early and first_picture is not None or pictures.budget.has_room_for(budget.pictures))
                            and pictures.screen.is_enabled())
                shown_instead = may_show and (looking.always() or not look)
                if traversal and not traversal.accepts(snap):
                    rep.error = UNVERIFIED
                    break
                if not traversal and not blind and not research and not shown_instead and should_read_pixels(snap, look, self.ex.dry_run):
                    # A planner that is about to be shown the window needs no list of the words in it:
                    # reading them took 294 ms for a whole window, and the picture says more.
                    vision.augment(snap, reader=self.reader)
                if self.ex.stop.is_set():
                    rep.stopped = True
                    break
                if request.field_labels and not blind:
                    answer = self._field_answer(request, snap, cloud)
                    rep.stopped = self.ex.stop.is_set() or (ticket is not None and not self.revision.is_current(ticket))
                    if not rep.stopped:
                        rep.answer, rep.finished = answer, True
                    break

                replan = False
                got_any = False
                chained = 0
                front = (self._front_context((snap.app or {}).get("bundle_id"), cloud)
                         if not blind and (cloud or takes_notes) else None)
                if browser_command and navigated and not blind:
                    if bundle != (snap.app or {}).get("bundle_id") or front.is_private or front.url != context.url:
                        rep.stopped, rep.error = True, "The destination changed"
                        break
                    navigated = False
                is_private_front = front is not None and front.is_private
                private_round = cloud and is_private_front
                research_touched_private |= bool(research and private_round)
                if conversation is not None and (private_round or previous_was_private):
                    conversation.reset()
                where = self._where(snap, cloud, front) if takes_notes and not blind else ""
                if is_private_front:
                    # A task wandered into a place that is the person's own: the planner is told so
                    # and is given nothing of it.
                    snap = axtree.Snapshot(app={"name": (snap.app or {}).get("name", ""), "bundle_id": (snap.app or {}).get("bundle_id", "")})
                if research and proof is not None:
                    rep.finished = not private_round and proof.verifies(self.reader, snap)
                    if not rep.finished:
                        rep.error = research.failure()
                    break
                hint = research.hint(snap) if research is not None and not private_round else ""
                page_notes = [] if private_round else notes
                app_given = [] if private_round else select.for_app(app_notes, snap)
                given = ([where] if where else []) + ([hint] if hint else []) + page_notes + app_given
                wants_picture = (may_show and pending_plan is None and bool(snap.elements)
                                 and (looking.always() or asked_to_look or by_sight or looking.is_needed(snap)))
                heard_front = None if blind else self._listen(None, front=True)
                ahead = roundpicture.start(pictures, snap, wants_picture and heard_front is None
                                           and replay_picture is None and first_picture is None)
                picture = None
                if wants_picture:
                    # With look.always every turn sees; otherwise a surface, no names, `look` or a click.
                    if replay_picture is not None:
                        picture = replay_picture(snap) if pictures.budget.count() else None
                    else:
                        picture = first_picture if early and first_picture is not None else roundpicture.take(
                            ahead, pictures, snap, heard_front)
                    if picture is None:
                        rep.record_picture_failure(looking.why_not_taken(pictures))
                if progress and not self._observe(progress, snap, picture):
                    if (rep.finished and picture is not None and picture is first_picture
                            and not pictures.ok_to_send(snap, picture)):
                        rep.finished = False
                        rep.error = UNVERIFIED
                    if escalation is not None and escalation.should_escalate(progress):
                        escalation.apply(progress)
                    else:
                        break
                elif escalation is not None and escalation.should_escalate(progress):
                    # The second step in a row that changed nothing: the upgrade gets the next turn
                    escalation.apply(progress)
                first_picture = None
                verify_list_end = False
                if automatic and progress and not private_round:
                    budget.advance(rounds, progress.has_new_effect)
                    if picture is None and replan_wait.confirm(
                        self.reader, progress, snap, self.chain_confirm_s, self.ex.stop.is_set, budget,
                    ):
                        rounds -= 1
                        continue
                    if budget.can_recheck(rounds) and progress.needs_final_scroll:
                        verify_list_end = True
                        budget.rounds = rounds
                    elif budget.can_recheck(rounds) and progress.expect_delayed_effect():
                        seconds = budget.wait()
                        if seconds is not None:
                            self.reader.pump(seconds)
                            rounds -= 1
                            continue
                if rounds > budget.rounds:
                    rep.error = UNVERIFIED
                    break
                if budget.is_spent(time.perf_counter() - t_start, rep.cost_usd):
                    rep.note = rep.error = budget.spent_note(time.perf_counter() - t_start, rep.cost_usd)
                    break
                if progress:
                    progress.planning()
                short_prompt = None
                if picture is not None and replay_picture is None and not pictures.ok_to_send(snap, picture):
                    picture = None
                    rep.record_picture_failure(looking.NOT_SENT)
                if picture is not None:
                    if self.ex.stop.is_set() or ticket is not None and not self.revision.is_current(ticket):
                        rep.note = looking.NOT_TAKEN
                        break
                    if (sight and "system" in inspect.signature(self.brain.plan).parameters
                            and research is None):
                        short_prompt = looking.sight_prompt()
                        if conversation is not None:
                            conversation.reset()
                    self._tell_picture(snap, picture)
                    rep.pictures += 1
                early_done = early_for(self, EvidenceRequest(rep, snap, picture),
                                       wants_early and not private_round and not budget.long and not blind)
                if early_done is not None:
                    self._tell_checking(True)
                wants_early = False
                if asked_to_look:
                    history.append(f"look   -> {looking.ATTACHED if picture is not None else looking.NOT_TAKEN}")
                    cannot_see = picture is None
                    asked_to_look = False
                told = [] if blind else projection.view(hidden_before=private_history_before, private=private_round,
                                                        windowed=budget.long or automatic)
                drafted = pending_plan is not None
                if traversal:
                    plan = iter((Action("scroll", text="down"),))
                elif pending_plan is not None:
                    plan, pending_plan = iter(pending_plan), None
                elif picture is not None and short_prompt:
                    # Worked on by sight alone: the short instructions, and of the read only what the picture shows.
                    plan = iter(self.brain.plan(lang, transcript, looking.alone(snap, picture), told, [picture.note()],
                                                picture=picture.data_url, system=short_prompt))
                elif picture is not None and conversation is not None and looking.always():
                    plan = iter(self.brain.plan(lang, transcript, snap, told, given + [picture.note()],
                                                conversation=conversation, picture=picture.data_url))
                elif picture is not None:
                    plan = iter(self.brain.plan(lang, transcript, snap, told, given + [picture.note()],
                                                picture=picture.data_url))
                elif conversation is not None:
                    plan = iter(self.brain.plan(lang, transcript, snap, told, given, conversation=conversation))
                elif takes_notes:
                    plan = iter(self.brain.plan(lang, transcript, snap, told, given))
                else:
                    plan = iter(self.brain.plan(lang, transcript, snap, told))
                reply = Reply(self.generation, snap)
                picture_available = picture is not None
                plan = reply.once(plan)
                held = []                           # (a line read ahead, the screen read it was checked on)
                while True:
                    action, bound = held.pop() if held else (next(plan, None), reply.generation)
                    if action is None:
                        break
                    if self.ex.stop.is_set():
                        rep.stopped = True
                        break
                    if budget.is_spent(time.perf_counter() - t_start, self._known_cost(rep)):
                        rep.note = rep.error = budget.spent_note(time.perf_counter() - t_start, self._known_cost(rep))
                        break
                    if ticket is not None and not self.revision.is_current(ticket):
                        rep.not_run(action.line(), SUPERSEDED_LINE, round((time.perf_counter() - t0) * 1e3, 1))
                        rep.stopped = True              # nothing more is done for words that are not the request
                        break
                    if not got_any and early_done is not None and early_done.is_finished():
                        rep.finished, rep.early_done = True, True
                        break
                    got_any = True
                    if verify_list_end and not is_forward_scroll(action):
                        rep.error = UNVERIFIED
                        break
                    if blind and (action.verb not in ("answer", "done", "open_app", "open_url")
                                  or navigated and action.verb not in ("answer", "done")):
                        rep.not_run(action.line(), ("skipped", "page hidden"), round((time.perf_counter() - t0) * 1e3, 1))
                        break
                    if not request.allows(action, snap):
                        rep.answer = rep.answer or request.abstention()
                        rep.finished = True
                        break
                    if research is not None:
                        correction = research.retry(action, snap)
                        if correction:
                            history.append(correction)
                        is_private = private_round or self._is_private_research_action(action, snap)
                        if correction or is_private:
                            research_rejections += 1
                            research_touched_private = research_touched_private or is_private
                            is_public_correction = bool(correction) and not is_private
                            research_public_invalid_only = research_public_invalid_only and is_public_correction
                            if recovery is not None:
                                recovery.record_rejection(is_public_correction)
                            replan = True
                            if research_rejections >= MAX_RESEARCH_REJECTIONS:
                                research_exhausted = research_public_invalid_only
                                rep.error = research.failure()
                            break
                        action = research.prepare(action, snap)
                        if recovery is not None:
                            recovery.accepted()
                    if action.verb == "done":
                        replan = self._judged_completion(
                            Completion(progress, EvidenceRequest(rep, snap, picture), private_round))
                        break
                    if action.verb in forbid and not (permit is not None and permit(action)):
                        rep.actions.append({"line": action.line(), "status": "skipped", "detail": "not allowed for a sentence without a known verb",
                                            "fallback": None, "risk": None, "ms": 0.0, "t": round((time.perf_counter() - t0) * 1e3, 1)})
                        break
                    if action.verb == "long":
                        if cloud and (max_rounds is None or automatic) and budget.lengthen():
                            history.append(longtask.LENGTHENED.format(rounds=budget.rounds))
                        continue
                    if action.verb == "wait" and cloud:
                        seconds = budget.wait()
                        if seconds is None:
                            rep.note = rep.error = longtask.NOTHING_CAME
                            break
                        if automatic and progress and not private_round:
                            progress.expect_delayed_effect()
                            budget.advance(rounds + 1, progress.has_new_effect)
                        longtask.waited(history, budget.waits)
                        self.reader.pump(seconds)
                        if budget.long:
                            rounds -= 1
                        round_wait.idle_wait = True
                        replan = True
                        break
                    if action.verb == "wait":                 # the selector thinks the command is unfinished
                        rep.waited = True
                        break
                    if action.verb == "type" and action.text and not cloud:
                        action = replace(action, text=dictated.whole(transcript, action.text, lang))
                    if action.verb == "answer":
                        evidence = TurnEvidence(read_results, picture_available, requested_evidence or picture is not None)
                        rep.answer = request.answer(action.text or "", snap, evidence)
                        history.append(replace(action, text=rep.answer).line())
                        if single_action:
                            replan = progress.request_finish() if progress else False
                            rep.finished = not replan and not rep.error
                            break
                        continue
                    if action.verb == "look":
                        requested_evidence = True
                        if cannot_see:
                            history.append(f"look   -> {looking.NOT_TAKEN}")
                        elif not may_show or pictures.budget.is_spent:
                            history.append(f"look   -> {looking.TURNED_OFF}")
                        else:
                            asked_to_look = True          # what it got is told when the picture is taken, or cannot be
                        round_wait.read_only_replan = True
                        replan = True
                        break
                    if action.verb == "read":
                        requested_evidence = True
                        note, read_results = self._read(cloud)
                        notes[:] = [note]
                        history.append(historyprivacy.READ_HINT)
                        if (research is not None and not private_round and front is not None
                                and not front.is_private and self._is_browser((snap.app or {}).get("bundle_id"))
                                and self._is_web_url(front.url) and len(read_results) == 2 and read_results[1]):
                            research.read(read_results[1:])
                        round_wait.read_only_replan = True
                        replan = True
                        break
                    if is_stale(action, bound, self.generation) and not is_same_element(reply.snapshot, snap, action):
                        revived = revive_point_line(PointLine(action, reply.snapshot, snap, picture, pictures))
                        if revived is None:
                            rep.stale_dropped += 1
                            rep.not_run(action.line(), STALE_LINE, round((time.perf_counter() - t0) * 1e3, 1))
                            history.append(f"{action.line()}   -> {STALE}: {STALE_READ}")
                            replan = True
                            break
                        action, rep.stale_kept = revived, rep.stale_kept + 1
                    # Small models do not always say `done`: proposing again what was just
                    # executed means there is nothing left to do. "The same" is the same verb on
                    # the same thing: after the screen changed, an id can belong to another element.
                    target = snap.get(action.target) if action.target is not None else None
                    key = repeat_key(action, target.label if target is not None else None)
                    again = key == previous if action.target is not None else action.line() in history
                    if progress and not progress.can_run(action, snap):
                        break
                    if (cloud or traversal) and len(rep.actions) >= self.max_steps:
                        rep.note = rep.error = longtask.STEP_LIMIT
                        break
                    if not cloud and again and action.verb not in ("key", "scroll"):
                        rep.finished = True
                        rep.repeated = action.line()
                        break
                    heard = self._listen(snap)                # what the app says from here on is about this action
                    if research and action.verb == "type":
                        proof = NoteProof()
                        if not proof.prepare(self.reader, snap, action.text or ""):
                            rep.error = research.failure()
                            break
                    res = self.ex.run(action, snap, lang)
                    is_browser = cloud and self._is_browser((snap.app or {}).get("bundle_id"))
                    direct = res.status == DONE and not (self.ex.dry_run or res.fallback or res.risk)
                    round_wait.record_action(action, heard if cloud else None, is_browser=is_browser,
                                             requires_proof=proof is not None,
                                             snapshot=snap if direct and research is None else None,
                                             read_back=settling.effect_was_read_back(res.detail))
                    if research and res.status == DONE:
                        research.applied(action)
                    now = time.perf_counter()
                    touched = snap.get(action.target) if action.target is not None and snap is not None else None
                    rep.actions.append({"line": res.action, "status": res.status, "detail": res.detail,
                                        "kind": touched.kind if touched is not None else "",
                                        "fallback": res.fallback, "risk": res.risk, "ms": res.ms,
                                        "label": res.label, "app": res.app, "drafted": drafted,
                                        "t": round((now - t0) * 1e3 - res.ms, 1)})
                    acted = True
                    if keep_words():
                        self.log(f"  {res.status:8s} {res.action}" + (f"   ({res.detail})" if res.detail else ""))
                    else:
                        self.log(f"  {res.status:8s} {redact_line(res.action)}")
                    from .actiontiming import is_effective_action
                    if rep.ms_to_first_action is None and is_effective_action(res.status, action.verb):
                        rep.ms_to_first_action = round((now - t0 - res.ms / 1e3) * 1e3, 1)
                    if res.status == STOPPED:
                        rep.stopped = True
                        break
                    if res.status == REFUSED:
                        rep.refused = True                    # the user said no: the request ends here
                        break
                    if res.detail == command_target.WINDOW_CLOSED:
                        rep.stopped, rep.error = True, res.detail
                        break
                    if traversal and res.status != DONE:
                        rep.error = UNVERIFIED
                        break
                    if not res.ok:
                        history.append(f"{res.action}   -> {res.status}: {res.detail}")
                        replan = True
                        break
                    copy_line = f"{res.action}   -> {res.status}" if action.verb == "copy" and not cloud else ""
                    shown = not cloud or getattr(self.brain, "sees_content", True)       # a file's name is content
                    effect = res.detail[:120] if action.verb == "drag" and res.detail and shown else ""
                    entry = copy_line or res.action + (f"   -> {effect}" if effect else "")
                    completed = action.verb if res.status == DONE and not self.ex.dry_run else None
                    projection.append_result(entry, completed)
                    previous = key
                    replan = replan or single_action
                    if action.verb in TREE_CHANGING or action.verb in ('type', 'focus'):
                        read_results = []
                        picture_available = False
                    budget.waits = 0
                    pressed = touched.handle if action.verb == "press" and touched is not None and action.start is None else None
                    if progress:
                        progress.applied(action, snap)
                    by_sight = picture is not None and action.start is not None
                    if blind and action.verb in ("open_app", "open_url"):
                        navigated = replan = True
                        self.generation += 1
                        break
                    if research and action.verb in (*TREE_CHANGING, "type", "focus"):
                        self.generation += 1
                        replan = True
                        break
                    if progress and progress.goal is not None:
                        replan = True
                        break
                    if action.verb in TREE_CHANGING or (progress and action.verb in ("type", "focus")):
                        self.generation += 1
                        nxt = next(plan, None)
                        if nxt is not None and nxt.verb == "done":
                            if progress:
                                replan = self._verify_completion(progress, snap, pressed, pictures)
                            else:
                                rep.finished = True
                            break
                        if nxt is not None and chained < self.max_chain and not self.ex.dry_run:
                            free = nxt.target is None and nxt.target2 is None
                            if free:
                                fresh = self._settled(snap, heard, settling.effect_was_read_back(res.detail))
                                self.generation += 1
                                opened = getattr(self.ex, "last_opened", None) if action.verb == "open_app" else None
                                transition = replace(action, text=opened) if opened else action
                                if not can_chain(snap, fresh, transition):
                                    change = Change(EvidenceRequest(rep, fresh, picture), snap)
                                    verdict = self._judged_replan(change, private_round)
                                    if verdict is False:
                                        snap, chained = fresh, chained + 1
                                        if progress and not progress.observe(snap):
                                            break
                                        held.append((nxt, self.generation))
                                        continue
                                    elapsed = round((time.perf_counter() - t0) * 1e3, 1)
                                    rep.not_run(nxt.line(), (STALE, STALE_CHAIN), elapsed)
                                    rep.stopped, replan = verdict is None, verdict is True
                                    break
                                snap, chained = fresh, chained + 1
                                if progress and not progress.observe(snap):
                                    break
                                held.append((nxt, self.generation))
                                continue
                            self.reader.pump(self.chain_settle_s)
                            fresh = self._once_it_answers(self._read_front(None), pressed)
                            self.generation += 1
                            if action.verb in ("type", "focus") and not is_same_element(reply.snapshot, fresh, nxt):
                                snap = fresh
                                held.append((nxt, reply.generation))
                                continue
                            if still_applies(snap, fresh, nxt) and (
                                    is_same_element(reply.snapshot, fresh, nxt) or can_chain_points(snap, fresh, nxt)
                                    or self._judged_replan(
                                        Change(EvidenceRequest(rep, fresh, picture), snap), private_round) is False):
                                if progress and not progress.observe(fresh):
                                    break
                                snap, chained = fresh, chained + 1
                                held.append((nxt, self.generation))
                                continue
                        replan = True
                        break
                plan.close()
                if early_done is not None:
                    self._tell_checking(False)
                rep.sent_again += len(reply.sent_again)
                if not traversal:
                    self._account(rep)
                if escalation is not None and escalation.should_escalate(progress):
                    escalation.apply(progress)
                    replan = True
                if private_round:
                    private_history_before = len(history)
                previous_was_private = private_round
                wants_early = acted
                if rep.finished or rep.stopped or rep.refused or rep.error or not replan or not got_any:
                    break
                if rounds >= budget.rounds and progress and not progress.awaiting_effect:
                    rep.error = UNVERIFIED
                    break
                self._settle_seconds.append(replan_wait.finish_round(
                    self.reader, round_wait, cloud=cloud, stopped=self.ex.stop.is_set,
                    research_rejected=research_rejections > rejections_before, read_window=self._window_only))
        except BrainError as error:
            if self.ex.stop.is_set():
                rep.stopped = True
            else:
                rep.error = str(error)

            self._account(rep)
        finally:
            self._tell_checking(False)
            if escalation is not None:
                escalation.restore()
            if recovery is not None:
                recovery.restore()
            if conversation is not None and callable(getattr(self.brain, "new_conversation", None)):
                conversation.reset()
        rep.ms_total = round((time.perf_counter() - t_start) * 1e3, 1)
        if rep.finished and ticket is not None and not self.revision.is_current(ticket):
            rep.finished, rep.stopped, rep.answer = False, True, ""
        if research and not (rep.finished or rep.error or rep.stopped or rep.refused):
            rep.error = research.failure()
        record_outcome = getattr(self.brain, "record_outcome", None)
        if progress and record_outcome:
            record_outcome(progress)
        record_research = getattr(self.brain, "record_research_outcome", None)
        if research and record_research:
            proved = proof is not None and rep.finished and not research_touched_private
            record_research(ResearchResult(rep, proved, research_exhausted and not research_touched_private))
        rep.settle_ms = list(self._settle_seconds)
        rep.picture_ms = roundpicture.timing_ms(pictures)
        self._write(rep)
        return rep

    def _picture_enabled(self) -> bool:
        return looking.is_enabled()

    def _budget(self, rounds: int) -> longtask.Budget:
        return longtask.Budget(rounds, self.max_pictures)

    def _observe(self, progress: Progress, snapshot: axtree.Snapshot, picture: looking.Picture | None) -> bool:
        goal = progress.goal
        if picture and not snapshot.scope and goal and goal.readings and goal.inspect(snapshot) != Outcome.REACHED:
            labels = read_goal_text(picture, self.recognize)
            snapshot = replace(snapshot, texts=[*snapshot.texts, *labels])

        if self.ex.stop.is_set() or ends_for_closed_window(progress.report):
            progress.report.stopped = True
            return False

        return progress.observe(snapshot, picture)

    def _tell_picture(self, snap, picture: looking.Picture) -> None:
        """Tell whoever listens that the planner is about to be given a picture of this read."""
        if self.on_picture is not None:
            self.on_picture((snap.app or {}).get("name") or "", looking.is_of_a_surface(snap, picture))

    def _tell_checking(self, is_checking: bool) -> None:
        """Tell whoever listens, once per change, that a judge request for this task is in flight."""
        if is_checking == self._is_checking:
            return

        self._is_checking = is_checking
        if self.on_checking is not None:
            self.on_checking(is_checking)

    def _judged_completion(self, completion: Completion) -> bool:
        """Ask the judge whether a declared done needs another turn, while the client is told of the check."""
        self._tell_checking(True)
        try:
            return self.judging.complete(completion)
        finally:
            self._tell_checking(False)

    def _judged_replan(self, change: Change, is_private: bool) -> bool | None:
        """Ask the judge whether an unexpected change needs a new plan, while the client is told of the check."""
        self._tell_checking(True)
        try:
            return self.judging.replan(change, is_private)
        finally:
            self._tell_checking(False)

    def _conversation(self, cloud: bool):
        """Create the optional task-scoped exchange."""
        from .fast import config
        factory = getattr(self.brain, "new_conversation", None)
        if cloud and callable(factory):
            return factory()
        if not cloud or not config().get("planner_conversation", False) or not _takes_conversation(self.brain):
            return None
        from .conversation import Conversation
        from .planner import system_prompt
        return Conversation(system_prompt())

    def _once_it_answers(self, snap, pressed):
        """The read the next turn is planned on, waiting while a just-pressed control is shown as busy."""
        if pressed is None or getattr(self.ex, "dry_run", False):
            return snap
        from .fast import config
        deadline = self.monotonic() + float(config().get("busy_wait_s", 3.0))
        while self.monotonic() < deadline and not self.ex.stop.is_set():
            there = next((e for e in snap.elements if e.handle is not None and e.handle == pressed), None)
            if there is None or there.enabled:
                break
            self.reader.pump(0.25)
            snap = self._read_front(None)
            self.generation += 1
        return snap

    def _settled(self, snap, heard, read_back: bool = False):
        """Wait for the current window to settle before sending an element-free action."""
        settle = settling.Settle(settling.waits_for(_waits(), self.chain_settle_s + self.chain_confirm_s),
                                 self._window_only, self.reader.pump, self.ex.stop.is_set, self.monotonic,
                                 self.chain_settle_s, self.chain_confirm_s, self.chain_poll_s)
        fresh, spent = settle.before_next(snap, heard, read_back)
        self._settle_seconds.append(spent)

        return fresh

    def _window_only(self):
        """A quick read of the window in front, for knowing whether it is still moving."""
        return axtree.capture(self.reader, menus=False, max_nodes=600, budget_s=0.4)

    def _field_answer(self, request: AnswerRequest, snapshot: axtree.Snapshot, cloud: bool) -> str:
        """Consult the current page locally when a requested field is missing."""
        answer = request.field_answer(snapshot, [])
        if answer or snapshot.scope:
            return answer or request.abstention()

        _, rows = self._read(cloud)

        return request.field_answer(snapshot, rows) or request.abstention()

    def _known_cost(self, report: Report) -> float:
        call = self.brain.last
        if not getattr(self.brain, "cloud", False) or call is None:
            return report.cost_usd
        if report.brain_calls and report.brain_calls[-1].get("_id") == id(call):
            return report.cost_usd

        return report.cost_usd + (call.cost_usd or 0.0)

    def _account(self, rep: Report) -> None:
        c = self.brain.last
        if c is None or (rep.brain_calls and rep.brain_calls[-1].get("_id") == id(c)):
            return
        rep.brain_calls.append({"_id": id(c), "provider": c.provider, "model": c.model,
                                "route": getattr(c, "route", ""), "ms_first_line": c.ms_first_line,
                                "ms_total": c.ms_total, "prompt_tokens": c.prompt_tokens,
                                "completion_tokens": c.completion_tokens, "cost_usd": c.cost_usd, "text": c.text})
        if getattr(self.brain, "cloud", False):
            rep.cloud_calls += 1
            rep.cost_usd = round(rep.cost_usd + (c.cost_usd or 0.0), 6)

    def _write(self, rep: Report) -> None:
        self.record_judging(rep)
        fields = log_fields(rep, keep_words())
        append_jsonl(LOG, {"time": round(time.time(), 3), **fields})
