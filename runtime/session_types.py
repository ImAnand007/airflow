from dataclasses import dataclass, field

from .result import DONE, STALE
from .revision import STALE_READ


@dataclass(frozen=True)
class FrontContext:
    url: str | None


@dataclass
class Report:
    lang: str
    transcript: str
    actions: list = field(default_factory=list)       # [{"line", "status", "detail", "ms", "t"}]
    brain_calls: list = field(default_factory=list)   # [{"ms_first_line", "ms_total", "cost_usd", ...}]
    ms_to_first_action: float | None = None           # from t0 (end of speech when given) to the first executed action
    ms_total: float = 0.0
    finished: bool = False                            # the brain said `done` (or repeated itself)
    waited: bool = False                              # the selector answered `wait` on the final transcript
    repeated: str = ""                                # the repeated line that ended the command, if any
    stopped: bool = False
    refused: bool = False                             # the user answered no to a confirmation
    answer: str = ""                                  # what the brain has to tell the user (a result, a reply)
    is_answer_unchecked: bool = False                 # it was written before its effect was seen, or its done was sent back
    calls_when_told: int = 0                          # replies of the planner that had ended when it was told
    is_answer_sent_back: bool = False                 # its own done was sent back, before a later reply did more
    is_answer_last: bool = False                      # the judge ended the task on it, with nothing done after it
    is_answer_outrun: bool = False                    # a later reply went on changing the screen: it tells an older state
    sent_back_answers: list[str] = field(default_factory=list)     # those whose done the judge asked to look at again
    error: str = ""
    is_unanswered: bool = False                       # the planner could not be asked: no answer, account or budget
    note: str = ""
    no_effect_steps: int = 0
    cloud_calls: int = 0
    is_cloud_plan: bool = False                       # the cloud planner planned it, not the local selector
    cost_usd: float = 0.0
    sent_again: int = 0                               # lines a planner's stream sent a second time, run once
    pictures: int = 0                                 # turns of the planner that were given a picture of the screen
    picture_ms: list[float] = field(default_factory=list)     # per-take milliseconds of the screen pictures
    settle_ms: list[float] = field(default_factory=list)      # per-settle milliseconds of the waits after an action
    picture_failures: list[str] = field(default_factory=list)  # short codes for wanted pictures that could not be taken
    judge_calls: int = 0                              # questions put to the judge this task
    judge_ms: float = 0.0                             # what those questions cost in time
    judge_fallbacks: int = 0                          # questions the model judge could not answer
    judge_objections: int = 0                         # declared dones the judge sent back for another look
    judge_overruled: int = 0                          # second dones accepted after that objection
    early_done: bool = False                          # the judge finished the task before the next reply ran
    stale_kept: int = 0                               # lines kept on a fresh read because their picture did not change
    stale_dropped: int = 0                            # lines of the same check that were stale and replanned
    actions_at_fresh_replan: int | None = None        # actions recorded when the current turn planned on a fresh read
    seen: tuple | None = None                         # last screen read, its app's watch and count, for the next caller

    @property
    def executed(self) -> list[str]:
        """Return the action lines that ran and finished."""
        return [a["line"] for a in self.actions if a["status"] == DONE]

    def tell(self, answer: str, *, is_unchecked: bool = False) -> None:
        """Keep what the person is told, and whether it still has to be checked against the screen."""
        self.answer, self.is_answer_unchecked = answer, is_unchecked
        self.calls_when_told = len(self.brain_calls)
        self.is_answer_outrun = self.is_answer_sent_back = False

    def goes_on_after_its_answer(self) -> None:
        """Note a step that changed the screen or a file: one of a later reply than the answer leaves that answer behind."""
        self.is_answer_outrun = self.is_answer_outrun or bool(self.answer) and len(self.brain_calls) > self.calls_when_told

    def send_back(self) -> None:
        """Note that a done was sent back: the answer it came with, not one from before more work, may be wrong."""
        self.is_answer_unchecked = True
        self.is_answer_sent_back = self.is_answer_sent_back or bool(self.answer) and not self.is_answer_outrun

    def not_run(self, line: str, reason: tuple[str, str], at_ms: float, stale_reason: str = "generation") -> None:
        """Keep a line that was not run, with the status and the detail that say why."""
        status, detail = reason
        self.actions.append({"line": line, "status": status, "detail": detail, "fallback": None, "risk": None,
                             "ms": 0.0, "t": at_ms})
        if status == STALE:
            self.actions[-1]["stale_reason"] = stale_reason

    def drop_stale(self, line: str, at_ms: float, history: list[str], reason: tuple[str, str]) -> None:
        """Keep a line whose place on the screen changed before it ran, here and in what the planner is told."""
        code, told = reason
        self.stale_dropped += 1
        self.not_run(line, (STALE, STALE_READ), at_ms, code)
        history.append(f"{line}   -> {STALE}: {told}")

    def record_picture_failure(self, code: str) -> None:
        """Keep a short code for a wanted picture that could not be taken, and say so once."""
        from .look import NOT_TAKEN
        self.picture_failures.append(code)
        self.note = self.note or NOT_TAKEN
