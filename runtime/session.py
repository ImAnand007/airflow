from __future__ import annotations

import os
import time
from collections.abc import Callable
from dataclasses import replace

from . import axtree, chainfollow, clickmark, dictated, historyprivacy, longtask, look as looking
from . import briefing, onwatch, planhints, plandispatch, replanwait, roundpicture, settling, surface, vision
from . import callrecord, diagnostics, environment, fast, hitcheck, otherside, routing, target as command_target
from .appnotes import select
from .perception.repaint import Repaint
from .perception.turn import VisualTurn
from .privatelog import MAX_LOG_BYTES as MAX_LOG_BYTES, append_jsonl as append_jsonl
from .actions import TREE_CHANGING
from .aiming.surface import A_PLACE
from .answerrequest import AnswerRequest
from .chain import already_held, ends_for_closed_window, repeat_key
from .closing import Closing, close_report, is_written_ahead, nothing_came
from .escalation import Escalation
from .executor import DONE, REFUSED, STALE, STOPPED, Executor
from .goingon import ResumedSession, goes_on
from .incremental.adapter import NativeOcrCache
from .intelligence.catalog import FAST, THINKING
from .judging.completion import Completion, report_allows_success
from .judging.evidence import EvidenceRequest
from .judging.hooks import JudgedSession, early_for
from .judging.progress import JudgingProgress
from .mishaps import Mishaps, attempt
from .moving.limits import PlaceLimits
from .moving.pace import Pace
from .notebook import PageReads
from .picturebudget import PictureBudget
from .picturescreen import PictureScreen
from .planner import ChatBrain
from .pointfresh import PointLine, revive_point_line
from .progress.described import visible_goal
from .progress.goals import Outcome
from .progress.messages import ANSWER_SIGHT_HINT
from .progress.reading import Recognizer, read_goal_text
from .progress.tracker import Progress, STUCK, UNVERIFIED
from .progress.traversal import Traversal
from .recall.delivery import RecallDelivery, RecallTurn
from .revision import STALE_READ, SUPERSEDED, Revision, followed, is_stale, located, next_reply, why_stale
from .rows import is_forward_scroll
from .session_policy import load_app_notes, load_waits as _waits, log_fields, recognize_lines as recognize_lines
from .session_policy import keep_words as keep_words, public_action_line as public_action_line
from .session_policy import redact_line as redact_line, refuses_unmasked, should_read_pixels as should_read_pixels
from .session_types import FrontContext as FrontContext, Report
from .sessionfront import SessionFront, not_answering
from .taskends import Ending, TaskEnds
from .turnwaits import TurnWaits
from .sturdy import SturdySurface, SturdyWords
from .world.hooks import LearnedSession, Opening

LOG = os.path.join(environment.variable("LOGS") or os.path.join(axtree.ROOT, "logs"), "session.jsonl")
SUPERSEDED_LINE = ("skipped", SUPERSEDED)
NOT_ALLOWED_LINE = ("skipped", "not allowed for a sentence without a known verb")
DETAIL_CHARS = 80            # how much of an action's detail the planner history keeps (a copy's first words)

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


def _elapsed_ms(start: float) -> float:
    return round((time.perf_counter() - start) * 1e3, 1)


class Session(SessionFront, JudgedSession, JudgingProgress, LearnedSession, ResumedSession):
    recognize: Recognizer = staticmethod(recognize_lines)
    debug_trace: Callable[[str], diagnostics.DebugTrace] = staticmethod(diagnostics.trace_for)
    monotonic = staticmethod(time.monotonic)
    screen_available: Callable[[], bool] = staticmethod(vision.available)
    chain_settle_s = 0.08    # what an action is given to start showing its effect
    chain_poll_s = 0.08      # between two reads of a screen that is still moving
    chain_confirm_s = 0.15   # before believing that an action changed nothing
    place_limits = PlaceLimits()     # how long a line of a reply waits for a place of the window to change
    max_pictures = longtask.MOST_PICTURES
    max_steps = longtask.MOST_STEPS
    picture_request: looking.PictureRequest | None = None
    _take_picture: Callable[[axtree.Snapshot], looking.Picture | None] | None = None
    revision: Revision | None = None     # the request's words (runtime/live.py): a line for older words never runs
    on_picture: Callable[[str, bool], None] | None = None   # (app, is a surface): a picture is about to go to the planner

    def __init__(self, brain, executor: Executor, reader, max_rounds: int = 6, settle_s: float = 0.35,
                 log=print, *, watch_factory: Callable[[], object | None] | None = None):
        """Store the collaborators; watch_factory builds the app watches, or runtime watches by default."""
        self.brain, self.ex, self.reader = brain, executor, reader
        self.max_rounds, self.settle_s, self.log = max_rounds, settle_s, log
        self.generation = 0      # one more for every read of the screen and every action that changes it
        self._settle_seconds: list[float] = []   # how long each wait after an action took, for the report
        make_watches = watches if watch_factory is None else watch_factory
        self.watches = None if getattr(executor, "dry_run", False) else make_watches()

    @goes_on
    def handle(self, transcript: str, lang: str, t0: float | None = None, history: list[str] | None = None,
               first_snap=None, forbid: tuple = (), look: bool = False, permit=None,
               max_rounds: int | longtask.AutomaticTurns | None = None,
               first_plan=None, sight: bool = False, first_picture=None,
               traversal: Traversal | None = None, first_observation: VisualTurn | None = None) -> Report:
        """Run with a fixed planner limit or an adaptive allowance for progress."""
        t_start, last_call = time.perf_counter() - self._spent_seconds(), self.brain.last
        cloud = bool(getattr(self.brain, "cloud", False))
        if traversal and (cloud or self.ex.dry_run or first_snap is not None or first_plan is not None):
            raise ValueError("local traversal requires a fresh local session")
        rep, debug = self._begin_report(lang, transcript, cloud), self.debug_trace(LOG)
        self._settle_seconds = list(rep.settle_ms)
        is_dry_run = bool(getattr(self.ex, "dry_run", False))
        if cloud and refuses_unmasked(rep):
            rep.ms_total = _elapsed_ms(t_start)
            self._write(rep)
            debug.end(diagnostics.outcome_status(rep))
            return rep
        single_action = bool(getattr(self.brain, "single_action", False))
        if single_action:
            first_plan = first_picture = None
        if first_plan is not None and first_snap is None:
            raise ValueError("first_plan needs the snapshot it was planned for")
        t0 = t_start if t0 is None else t0
        request, history = AnswerRequest(transcript, lang), list(history or [])
        previous = None                    # what the last action run here did on what it touched
        reads, takes_notes = PageReads(), plandispatch.accepts_parameter(self.brain, "notes")
        app_notes = load_app_notes() if takes_notes and not is_dry_run else []
        pending_plan = first_plan
        ticket = self.revision.ticket() if self.revision is not None else None
        takes_picture = not single_action and plandispatch.accepts_parameter(self.brain, "picture")
        sees = bool(getattr(self.brain, "sees_content", True))     # told only the names of controls: it is shown no window either
        controls = cloud and not sees
        window_picture_allowed = cloud and sees and not is_dry_run
        recall = RecallDelivery(transcript, lang)
        projection = historyprivacy.PlannerHistory(history, controls=controls)
        asked_to_look = cannot_see = by_sight = asked_to_see = False
        pressed = None                     # the control the last step pressed: a read waits while it is shown as busy
        shared = None                      # the screen the last planning turn got: the closing answer asks on it
        automatic = isinstance(max_rounds, longtask.AutomaticTurns)
        if hasattr(self.brain, "tier"):
            self.brain.tier = THINKING if automatic else FAST
        budget = self._budget((max_rounds.initial if automatic else max_rounds) if max_rounds is not None else self.max_rounds)
        budget.automatic = automatic and cloud
        chain_limit = int(fast.config()["chain_lines"])
        pictures = self.picture_request
        replay_picture = None
        if window_picture_allowed and takes_picture and pictures is None:
            if first_picture is None and not isinstance(self.brain, ChatBrain):
                replay_picture = self._take_picture
            screen = PictureScreen(self.reader, self._picture_enabled if replay_picture else looking.is_enabled)
            pictures = looking.PictureRequest(screen, PictureBudget(budget.pictures))
        tracks_progress = traversal is not None or (cloud and not is_dry_run)
        goal = traversal.goal if traversal else visible_goal(transcript, lang) if tracks_progress else None
        progress = Progress(rep, history, goal) if tracks_progress else None
        watch = onwatch.Watch(budget, progress if budget.automatic or max_rounds is None else None)
        other_side = otherside.OtherSide(self.reader, self.ex.stop.is_set, budget, pictures, self._window_only, watch=watch)
        escalation = Escalation.for_request(self.brain, transcript, lang) if progress is not None else None
        declare_done = lambda early=None: self.judging.complete(
            Completion(progress, EvidenceRequest(rep, snap, picture), automatic, early))
        ends, rounds, reply = TaskEnds(declare_done, watch), 0, None
        replan_wait = replanwait.ReplanWait(self.settle_s, _waits() if cloud else {}, clock=self.monotonic)
        conversation, brief = self._conversation(cloud), briefing.Briefing(transcript)
        turns, wants_early = TurnWaits.for_request(transcript, lang), False
        is_over = lambda: self.ex.stop.is_set() or self._was_superseded(ticket)
        may_run = lambda action: action.verb not in forbid or (permit is not None and permit(action))
        motion = SturdySurface(Pace(self.monotonic, self.reader, is_over), self.watches, self.place_limits,
                               self.ex if not (is_dry_run or getattr(self.ex, "active", False)) and may_run(A_PLACE) else None)
        words, mishaps = SturdyWords(motion.pace, self._window_only, watch, budget, history, lang), Mishaps(history)
        visual = first_observation or VisualTurn(is_over, motion.watch, repaint=Repaint(
            hitcheck.center_check(self.reader), hitcheck.point_check(self.reader, getattr(self.ex, "read_point", None)),
            motion.has_come))
        ocr_cache = self._ocr_cache()
        try:
            if not (is_dry_run or single_action or traversal or look or sight or request.field_labels or "press" in forbid):
                self._open_course(Opening(rep, history, t0, is_over, may_run))
            if rep.actions:                    # what was read, drawn or planned while the user spoke is of an older screen
                first_snap = first_picture = pending_plan = None
                visual.close()
            while not (rep.finished or rep.stopped) and (rounds < budget.rounds or (progress and progress.awaiting_effect)):
                rounds += 1
                acted, round_wait = False, replanwait.RoundState()
                if self._stop_if_requested(rep):
                    break
                elapsed = time.perf_counter() - t_start
                if budget.is_spent(elapsed, rep.cost_usd):
                    rep.note = rep.error = budget.spent_note(elapsed, rep.cost_usd)
                    break
                if ends_for_closed_window(rep):
                    break
                early = first_snap is not None           # this round works on what was read while the user spoke
                if first_snap is not None:
                    snap, rep.seen = first_snap, None     # read by someone else, some time ago: not vouched for
                else:
                    fresh_read = traversal or budget.waits or words.has_waited or (progress and progress.needs_fresh_read)
                    kept_read = None if fresh_read else motion.kept_read()
                    heard = None if fresh_read or kept_read else self._listen(None, front=True)
                    snap = kept_read or self._once_it_answers(self._read_front(traversal or heard), pressed)
                    pressed = None
                    rep.seen = (snap, heard) if heard is not None else None
                first_snap = None
                self.generation += 1
                rep.actions_at_fresh_replan = len(rep.actions) if rounds > 1 or self.goes_on_from else None
                if ends_for_closed_window(rep):
                    break                            # what was read is the user's app, never the planner's to see
                if not_answering(snap):
                    self.reader.pump(0.6)
                    snap = self._read_front(traversal)
                    first_picture = pending_plan = None     # a plan made for a read that did not answer does not run
                    self.generation += 1
                    if not_answering(snap):
                        rep.note = rep.error = "the app in front is not answering"
                        break
                visual.arm(snap, self.watches)
                may_show = (window_picture_allowed and takes_picture and pictures is not None
                            and (early and first_picture is not None or pictures.budget.has_room_for(budget.pictures))
                            and pictures.screen.is_enabled())
                shown_instead = may_show and (looking.always() or not look)
                if traversal and not traversal.accepts(snap):
                    rep.error = UNVERIFIED
                    break
                if not traversal and not shown_instead and should_read_pixels(snap, look, is_dry_run):
                    self._augment_vision(snap, ocr_cache)
                else:
                    ocr_cache.clear()
                if self._stop_if_requested(rep):
                    break
                if request.field_labels:
                    answer = self._field_answer(request, snap, cloud)
                    rep.stopped = self.ex.stop.is_set() or self._was_superseded(ticket)
                    if not rep.stopped:
                        rep.answer, rep.finished = answer, True
                    break

                watch.saw(snap)
                replan, got_any, ran = False, False, 0
                front = self._front_context() if takes_notes else None
                where = self._where(snap, cloud, front) if takes_notes else ""
                page_notes = reads.turn_notes(controls=controls)
                app_given = select.for_app(app_notes, snap) + (brief.notes(snap) if sees else [])
                given = ([where] if where else []) + page_notes + app_given + self._learned_notes(snap)
                if cloud and takes_notes:
                    given += planhints.planner_notes(budget, rep, rounds) + (watch.notes() if sees else [])
                given += recall.notes(RecallTurn(bundle_id=str((snap.app or {}).get("bundle_id") or ""),
                    is_guided=bool(getattr(self.ex, "active", False)), is_dry_run=is_dry_run,
                    sees_content=sees, is_cloud=cloud, is_draft=first_plan is not None, accepts_notes=takes_notes,
                    conversation=conversation))
                wants_picture = (may_show and pending_plan is None and bool(snap.elements)
                                 and (looking.always() or asked_to_look or by_sight or looking.is_needed(snap)))
                is_quiet = not (budget.waits or words.has_waited or asked_to_look or motion.is_moving)
                heard_front = self._listen(None, front=True) if is_quiet else None
                ahead = roundpicture.start(pictures, snap, wants_picture and heard_front is None
                                           and replay_picture is None and first_picture is None)
                picture = None
                if wants_picture:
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
                        rep.finished, rep.error = False, UNVERIFIED
                    if escalation is None or not escalation.advance(progress):
                        break
                elif escalation is not None and not escalation.advance(progress) and rep.error:
                    break
                first_picture, verify_list_end = None, False
                if progress and (automatic or budget.long):
                    budget.advance(rounds, progress.has_new_effect, elapsed=elapsed, actions=len(rep.actions))
                    if automatic and picture is None and replan_wait.confirm(
                        self.reader, progress, snap, self.chain_confirm_s, self.ex.stop.is_set, budget):
                        rounds -= 1
                        continue
                    if automatic and budget.can_recheck(rounds) and progress.needs_final_scroll:
                        verify_list_end = True
                        budget.rounds = rounds
                    elif budget.can_recheck(rounds) and other_side.should_recheck(progress, picture):
                        if other_side.recheck(budget.recheck_wait(otherside.SLICE_SECONDS), time.perf_counter() - t_start):
                            rounds -= 1
                            continue
                if rounds > budget.rounds:
                    rep.error = UNVERIFIED
                    break
                elapsed, short_prompt = time.perf_counter() - t_start, None
                if budget.is_spent(elapsed, rep.cost_usd):
                    rep.note = rep.error = budget.spent_note(elapsed, rep.cost_usd)
                    break
                if progress:
                    given += progress.planning(sees)
                    reads.keep_place(progress.trips.returns.take() if cloud and sees and takes_notes else "", lambda: self._read(cloud))
                if escalation is not None:
                    escalation.planned()
                if picture is not None and replay_picture is None and not pictures.ok_to_send(snap, picture):
                    picture = None
                    rep.record_picture_failure(looking.NOT_SENT)
                    pictures.remember_click(None, None, None)
                if picture is not None:
                    if self._stop_if_requested(rep) or self._was_superseded(ticket):
                        rep.note, rep.stopped = looking.NOT_TAKEN, True
                        break
                    if sight and looking.is_needed(snap) and plandispatch.accepts_parameter(self.brain, "system"):
                        short_prompt = looking.sight_prompt()
                        if conversation is not None:
                            conversation.reset()
                    self._tell_picture(snap, picture)
                    rep.pictures += 1
                early_done = early_for(self, Completion(progress, EvidenceRequest(rep, snap, picture)),
                                       wants_early and not budget.long)
                wants_early = False
                if asked_to_look:
                    history.append(f"look   -> {looking.outcome(picture, snap)}")
                    cannot_see = picture is None
                    asked_to_look = False
                told = projection.view(windowed=budget.long or automatic)
                drafted = pending_plan is not None
                motion.begin(snap, picture)
                planner_picture = picture or roundpicture.behind_menu(pictures, snap)
                if picture is not None and replay_picture is None and pictures is not None:
                    planner_picture = motion.told(pictures.for_planner(snap, picture))
                    if isinstance(pictures.screen, PictureScreen):
                        visual.begin(pictures.screen, snap, picture.observation)
                        planner_picture = motion.first_look(planner_picture, routing.activity_like(transcript, lang))
                debug.plan(rounds, planning=not drafted and traversal is None)
                plan, pending_plan = plandispatch.open_plan(plandispatch.PlanCall(
                    planner=self.brain, lang=lang, transcript=transcript,
                    snapshot=brief.screen(snap, history) if takes_notes else snap, picture=planner_picture,
                    told=told if conversation else briefing.told(told), given=given, short_prompt=short_prompt,
                    conversation=conversation, traversal=traversal, pending_plan=pending_plan, takes_notes=takes_notes))
                reply = next_reply(reply, self.generation, snap)
                picture_available = picture is not None
                plan = request.suggestions(reply.once(turns.lines(plan, budget.automatic)), picture.element_id if picture else None)
                plan = mishaps.lines(words.lines(motion.lines(brief.jottings.lines(plan), history)))
                held = []                           # (a line read ahead, the screen read it was checked on)
                while True:
                    action, bound = held.pop() if held else (next(plan, None), reply.generation)
                    if action is None:
                        break
                    if ran >= chain_limit:
                        replan = True
                        break
                    if self._stop_if_requested(rep):
                        break
                    elapsed = time.perf_counter() - t_start
                    cost = self._known_cost(rep)
                    if budget.is_spent(elapsed, cost):
                        rep.note = rep.error = budget.spent_note(elapsed, cost)
                        break
                    if self._was_superseded(ticket):
                        rep.not_run(action.line(), SUPERSEDED_LINE, _elapsed_ms(t0))
                        rep.stopped = True              # nothing more is done for words that are not the request
                        break
                    if not got_any and early_done is not None and early_done.is_finished():
                        rep.finished, rep.early_done = True, True
                        break
                    if not got_any:
                        motion.reply_begins()
                    got_any = True
                    if verify_list_end and not is_forward_scroll(action):
                        rep.error = UNVERIFIED
                        break
                    if not request.allows(action, snap):
                        rep.answer = rep.answer or request.abstention()
                        rep.finished = True
                        break
                    if action.verb == "done":
                        if progress is None and not cloud:
                            rep.finished = report_allows_success(rep)
                            if not rep.finished and not rep.error:
                                rep.error = UNVERIFIED
                            break
                        replan = watch.sends_back_done(has_acted=ran > 0) or declare_done(early_done)
                        break
                    if not may_run(action):
                        rep.not_run(action.line(), NOT_ALLOWED_LINE, _elapsed_ms(t0))
                        break
                    if action.verb == "long":
                        if cloud and (max_rounds is None or automatic) and budget.lengthen():
                            history.append(budget.extension_note())
                        continue
                    if action.seconds is not None or action.is_trap:      # the planner timed the next line itself
                        round_wait.read_only_replan = replan = True
                        if action.awaits_words or motion.can_watch(action):
                            round_wait.idle_wait = True
                            if watch.waits(action, snap, has_acted=ran > 0):
                                self._teach_nothing()
                        if action.awaits_words and (came := words.hold(action, plan, reply, snap, has_acted=ran > 0)):
                            self.generation, snap = self.generation + 1, came
                            visual.arm(snap, self.watches)
                            continue
                        if not action.awaits_words and motion.holds(action, history, is_on_watch=watch.is_on):
                            continue
                        break
                    if action.verb == "wait" and not cloud:   # the selector thinks the command is unfinished
                        rep.waited = True
                        break
                    if action.verb == "wait":
                        if watch.waits(action, snap, has_acted=ran > 0):
                            self._teach_nothing()
                        seconds = budget.begin_wait(after_action=ran > 0 and not (watch.is_on and action.text))
                        if seconds is None:
                            rep.note = rep.error = nothing_came(lang)
                            break
                        settled = round_wait.begin_wait(snap, turns.awaits_others(budget.long))
                        if progress and (automatic or budget.long):
                            other_side.began(progress, picture, settled)
                            budget.advance(rounds + 1, progress.has_new_effect, elapsed=elapsed, actions=len(rep.actions))
                        longtask.waited(history, budget.waits)
                        round_wait.is_still = other_side.hold(seconds, time.perf_counter() - t_start, history, settled)
                        replan = round_wait.idle_wait = True
                        break
                    if action.finds_itself:
                        left = self._follow_learned(action, plan, history, snap)
                        acted = round_wait.idle_wait = True          # it waited for the screen itself
                        self.generation += 1
                        if left is None:
                            replan = not progress or progress.missed(action)
                            break
                        snap = self._screen_for(left, snap)
                        held.append((left, self.generation if left.target is None else reply.generation))
                        continue
                    if action.verb == "type" and action.text and not cloud:
                        action = replace(action, text=dictated.whole(transcript, action.text, lang))
                    if action.verb == "answer":
                        rep.tell(action.text or "", is_unchecked=is_written_ahead(rep, ran))
                        history.append(action.line())
                        if single_action:
                            replan = progress.request_finish() if progress else False
                            rep.finished = not replan and not rep.error
                            break
                        if cloud and not picture_available and not reads.has_evidence and not asked_to_see:
                            asked_to_see = replan = True
                            history.append(ANSWER_SIGHT_HINT)
                            break
                        continue
                    if action.verb in ("look", "read"):
                        if action.verb == "read":
                            note, rows = self._read(cloud)
                            reads.remember(note, rows)
                            history.append(historyprivacy.READ_HINT)
                        elif cannot_see:
                            history.append(f"look   -> {looking.outcome(None, snap)}")
                        elif not may_show or pictures.budget.is_spent:
                            history.append(f"look   -> {looking.refusal(may_show)}")
                        else:
                            asked_to_look = True          # what it got is told when the picture is taken, or cannot be
                        round_wait.read_only_replan = replan = True
                        break
                    if is_stale(action, bound, self.generation):
                        revived = (followed(reply.planned(action), snap, action)
                                   or revive_point_line(PointLine(action, reply.snapshot, snap, picture, pictures)))
                        if revived is None:
                            rep.drop_stale(action.line(), _elapsed_ms(t0), history, ("generation", STALE_READ))
                            debug.rejected(action.verb, STALE, "generation")
                            replan = not progress or progress.missed(action)
                            break
                        action, rep.stale_kept = revived, rep.stale_kept + int(action.start is not None)
                    target = snap.get(action.target) if action.target is not None else None
                    key = repeat_key(action, target.label if target is not None else None)
                    again = key == previous or (action.target is None and action.line() in history)
                    if progress and not progress.can_run(action, snap):
                        break
                    if (cloud or traversal) and budget.reached_step_limit(len(rep.actions), self.max_steps):
                        rep.note = rep.error = longtask.STEP_LIMIT
                        break
                    if not cloud and again and action.verb not in ("key", "scroll"):
                        rep.finished, rep.repeated = True, action.line()
                        break
                    self.ex.point_origin = surface.sent_frame(reply.snapshot, picture, getattr(self.brain, "last", None))
                    at_once = motion.takes(action, snap, self.ex)
                    if not at_once and not motion.lets(action.line(), history):
                        break
                    heard = self._listen(snap)                # what the app says from here on is about this action
                    chained_key = action.verb == "key" and snap is not reply.snapshot
                    read = self._window_only if chained_key else (lambda: self._read_front(None))
                    debug.dispatch(action.verb)
                    checked = snap if at_once else visual.confirmed(action, snap, self.ex.point_origin, read)
                    if self._stop_if_requested(rep) or self._was_superseded(ticket):
                        rep.stopped = True
                        break
                    if checked is None:
                        if pictures is not None:
                            pictures.discard_reuse()
                        rep.drop_stale(action.line(), _elapsed_ms(t0), history, (visual.reason, why_stale(visual.reason)))
                        debug.result(action.verb, STALE, visual.reason)
                        replan = not progress or progress.missed(action)
                        break
                    rep.stale_kept += int(checked is not snap)
                    self.generation += int(checked is not snap)     # the rest of the reply names the older numbers
                    action, snap = located(action, snap, checked), checked
                    held_result = already_held(action, snap)
                    res = mishaps.ran(held_result or self.ex.run(action, snap, lang, **motion.terms(at_once)))
                    touched = snap.get(action.target) if action.target is not None and snap is not None else None
                    callrecord.record_action(rep, callrecord.Ran(action, res, touched, drafted, time.perf_counter() - t0))
                    self._keep_step(action, snap, res)
                    if pictures is not None:
                        if surface.is_web_document(snap):     # a page draws without its browser reporting a change
                            pictures.discard_reuse()
                        pressed = action if res.status == DONE and not is_dry_run and replay_picture is None else None
                        pictures.remember_click(snap, picture, pressed and clickmark.for_action(pressed), pressed)
                    ran += 1
                    is_browser = self._is_browser((snap.app or {}).get("bundle_id"))
                    before = snap if res.status == DONE and not is_dry_run else None
                    if motion.has_to_settle(at_once):
                        round_wait.record_action(action, heard if cloud else None, is_browser=is_browser,
                                                 snapshot=before, is_direct=not (res.fallback or res.risk),
                                                 read_back=settling.verified_success(res))
                    debug.result(action.verb, res.status)
                    acted = acted or not motion.unmet
                    logged = f"  {res.status:8s} {res.action}" + (f"   ({res.detail})" if res.detail else "")
                    self.log(logged if keep_words() else f"  {res.status:8s} {redact_line(res.action)}")
                    if res.status in (STOPPED, REFUSED):      # the user said no: the request ends here
                        rep.stopped, rep.refused = res.status == STOPPED, res.status == REFUSED
                        break
                    if res.detail == command_target.WINDOW_CLOSED:
                        rep.stopped, rep.error = True, res.detail
                        break
                    if traversal and res.status != DONE:
                        rep.error = UNVERIFIED
                        break
                    if not res.ok:
                        history.append(f"{res.action}   -> {res.status}: {res.detail}")
                        replan = bool(motion.unmet) or not progress or progress.missed(action)
                        break
                    copy_line = f"{res.action}   -> {res.status}" if action.verb == "copy" and not cloud else ""
                    effect = res.detail[:DETAIL_CHARS] if res.detail and (not cloud or sees) and not copy_line else ""   # a file's name is content
                    entry = copy_line or historyprivacy.named(res.action, touched if cloud and sees else None) + (f"   -> {effect}" if effect else "")
                    completed = action.verb if res.status == DONE and not is_dry_run else None
                    projection.append_result(entry, completed)
                    previous = key
                    replan = replan or single_action
                    if held_result is not None:
                        continue
                    if action.verb in TREE_CHANGING or action.verb in ('type', 'focus'):
                        picture_available = False
                    budget.reset_waits()
                    pressed = touched.handle if action.verb == "press" and touched is not None and action.start is None else None
                    if progress and at_once:
                        progress.sent(action)
                    elif progress:
                        progress.applied(action, snap, entry=len(history) - 1)
                    by_sight = picture is not None and action.start is not None
                    if at_once:                               # the next line does not wait for what this one did
                        round_wait.read_only_replan = replan = True
                        continue
                    if action.verb in TREE_CHANGING or (progress and action.verb in ("type", "focus")):
                        step = chainfollow.follow_chain(self, chainfollow.ChainState(
                            action=action, plan=plan, progress=progress, picture=picture,
                            pictures=pictures, snapshot=snap, reply=reply, heard=heard, pressed=pressed,
                            ran=ran, chain_limit=chain_limit, result=res, report=rep, history=history,
                            cloud=cloud, started=t0, is_browser=is_browser))
                        diagnostics.record_chain_rejection(debug, rep)
                        if step.snapshot is not None:
                            visual.after_step(action, snap, step.snapshot)
                            snap = brief.seen(step.snapshot)
                        self._settle_seconds.extend((step.spent,) if step.spent else ())
                        replan = replan if step.replan is None else step.replan
                        if step.action is None:
                            break
                        held.append((step.action, self.generation))
                        continue
                visual.close()
                plan.close()
                rep.sent_again += len(reply.sent_again)
                if not traversal:
                    self._account(rep)
                shared, wants_early = snap, acted
                got_any, replan = got_any or mishaps.has_cut_the_reply, replan or mishaps.has_cut_the_reply
                replan = ends.round_ended(Ending(rep, history, round_wait, cloud, got_any, acted, budget.continuing)) or replan
                rescue_left = rep.error == STUCK and escalation is not None and escalation.may_continue()
                if not rescue_left and (rep.finished or rep.stopped or rep.refused or rep.error or not replan):
                    break
                if rounds >= budget.rounds and progress and not progress.awaiting_effect:
                    rep.error = UNVERIFIED
                    break
                self._settle_seconds.append(replan_wait.finish_round(
                    self.reader, round_wait, cloud=cloud, stopped=self.ex.stop.is_set, read_window=self._window_only))
        except Exception as error:  # noqa: BLE001 - a fault costs this part of the request, never the app
            if not self._stop_if_requested(rep):
                self._record_fault(rep, error, mishaps, budget)
            if self.brain.last is not last_call:
                self._account(rep)
        finally:
            visual.close()
            motion.close()
            self.ex.point_origin = None
            notes = reads.finish(controls)
            ocr_cache.clear()
            if pictures is not None:
                pictures.remember_click(None, None, None)
            if escalation is not None:
                escalation.restore()
            if conversation is not None and callable(getattr(self.brain, "new_conversation", None)):
                conversation.reset()
        if rep.finished and self._was_superseded(ticket):
            rep.finished, rep.stopped, rep.answer = False, True, ""
        attempt("world", self._close_course)
        rep.ms_total = _elapsed_ms(t_start)
        record_outcome = getattr(self.brain, "record_outcome", None)
        if progress and record_outcome:
            attempt("outcome", lambda: record_outcome(progress))
        rep.settle_ms, rep.picture_ms = list(self._settle_seconds), roundpicture.timing_ms(pictures)
        if not self._starts_again(ticket):
            close_report(Closing(self.brain, rep, projection, shared, budget, self.ex.stop,
                                 self.revision, ticket, self._account, notes), self._write)
        debug.end(diagnostics.outcome_status(rep))
        return rep

    def _picture_enabled(self) -> bool:
        return looking.is_enabled()

    def _ocr_cache(self) -> NativeOcrCache:
        return NativeOcrCache()

    def _augment_vision(self, snapshot: axtree.Snapshot, incremental: NativeOcrCache) -> int:
        """Read the window's pixels through the task's incremental OCR cache."""
        return vision.augment(snapshot, reader=self.reader, allowed=self.screen_available, incremental=incremental)

    def _budget(self, rounds: int) -> longtask.Budget:
        return self._with_its_time(longtask.Budget(rounds, self.max_pictures))

    def _observe(self, progress: Progress, snapshot: axtree.Snapshot, picture: looking.Picture | None) -> bool:
        goal = progress.goal
        if picture and not snapshot.scope and goal and goal.readings and goal.inspect(snapshot) != Outcome.REACHED:
            labels = read_goal_text(picture, self.recognize)
            snapshot = replace(snapshot, texts=[*snapshot.texts, *labels])

        if self.ex.stop.is_set() or ends_for_closed_window(progress.report):
            progress.report.stopped = True
            return False

        self._saw(snapshot)
        return progress.observe(snapshot, picture)

    def _tell_picture(self, snap, picture: looking.Picture) -> None:
        """Tell whoever listens that the planner is about to be given a picture of this read."""
        if self.on_picture is not None:
            self.on_picture((snap.app or {}).get("name") or "", looking.is_of_a_surface(snap, picture))

    def _settled(self, snap, heard, read_back: bool = False):
        """Wait for the current window to settle before sending an element-free action."""
        waits = settling.waits_for(_waits(), self.chain_settle_s + self.chain_confirm_s)
        settle = settling.Settle(waits, self._window_only, self.reader.pump, self.ex.stop.is_set,
                                 self.monotonic, self.chain_settle_s, self.chain_confirm_s, self.chain_poll_s)
        fresh, spent = settle.before_next(snap, heard, read_back)
        self._settle_seconds.append(spent)

        return fresh

    def _known_cost(self, report: Report) -> float:
        call = self.brain.last
        if not getattr(self.brain, "cloud", False) or call is None:
            return report.cost_usd
        reported = report.brain_calls and report.brain_calls[-1].get("_id") == id(call)

        return report.cost_usd if reported else report.cost_usd + (call.cost_usd or 0.0)

    def _account(self, rep: Report) -> None:
        c = self.brain.last
        if c is None or (rep.brain_calls and rep.brain_calls[-1].get("_id") == id(c)):
            return
        callrecord.record_call(rep, c)
        if getattr(self.brain, "cloud", False):
            rep.cloud_calls += 1
            rep.cost_usd = round(rep.cost_usd + (c.cost_usd or 0.0), 6)

    def _write(self, rep: Report) -> None:
        self.record_judging(rep)
        fields = log_fields(rep, keep_words())
        append_jsonl(LOG, {"time": round(time.time(), 3), **fields})
