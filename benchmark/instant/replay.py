from __future__ import annotations

import time
from collections.abc import Iterable, Sequence

from benchmark.instant.hands import Asked, Hands, is_action, same
from benchmark.instant.scenes import Apps, Reader, Screen
from benchmark.instant.schema import MODEL, Case, Heard, Outcome, Verdict
from runtime import me
from runtime.fast import Router
from runtime.host import appcatalog
from runtime.live import LiveCommand

SURE = 1.0
READS_PER_WORD = 2             # a partial comes every 80 to 160 ms and a word takes about 330
SHORTEST_CUT_WORD = 4          # a longer word is first heard cut in the middle
PAUSES_MS = (160.0, 240.0)     # the silence that closes a command, before the 400 ms that end a sentence
MILLISECONDS = 1000.0


def replay(cases: Iterable[Case]) -> list[Outcome]:
    """Say every case word by word to the real command loop over its made-up screen."""
    previous = appcatalog.use(Apps())
    rules = Router(is_folder=lambda path: True)
    try:
        return [_say(case, rules) for case in cases]
    finally:
        appcatalog.use(previous)


def partials(said: str) -> list[tuple[str, int]]:
    """What is heard while a sentence is said, and how many words are still to come."""
    words = said.split()
    heard: list[tuple[str, int]] = []
    for count, word in enumerate(words, start=1):
        left = len(words) - count
        if len(word) >= SHORTEST_CUT_WORD:
            heard.append((" ".join([*words[:count - 1], word[:len(word) // 2]]), left + 1))
        heard.extend([(" ".join(words[:count]), left)] * READS_PER_WORD)

    return heard


def _say(case: Case, rules: Router) -> Outcome:
    screen = Screen(case.scene, case.language)
    reader, asked = Reader(screen), []
    hands = Hands(screen)
    live = LiveCommand(Asked("selector", reader, asked), hands, router=rules, log=lambda *_: None,
                       cloud=Asked("planner", reader, asked), decide=lambda note: None, forget=lambda *_: None,
                       vault_factory=lambda: me.Vault(profile_data={}))
    live.deliberate = True
    live.speech_started()
    lines: list[Heard] = []
    try:
        for text, left in partials(case.said):
            _hear(lines, hands, f"word {len(text.split())}", left, lambda text=text: _update(live, text, case, 0.0))
        for quiet in PAUSES_MS:
            _hear(lines, hands, "pause", 0, lambda quiet=quiet: _update(live, case.said, case, quiet))
        _hear(lines, hands, "end", 0, lambda: live.finish(case.said, case.language))
    finally:
        live.close()

    verdict = judge(case, [heard.line for heard in lines if is_action(heard.line)], asked)

    return Outcome(case, tuple(lines), tuple(asked), _decision_ms(case, rules, screen), verdict,
                   _is_early(case, lines))


def _update(live: LiveCommand, text: str, case: Case, quiet: float) -> None:
    live.update(text, case.language, quiet_ms=quiet, last_conf=SURE, fresh=not quiet)
    live.q.join()


def _hear(lines: list[Heard], hands: Hands, moment: str, left: int, say) -> None:
    before, start = len(hands.ran), time.perf_counter()
    say()
    lines.extend(Heard(line, moment, left, (at - start) * MILLISECONDS) for line, at in hands.ran[before:])


def _decision_ms(case: Case, rules: Router, screen: Screen) -> float:
    start = time.perf_counter()
    rules.parse(case.said, case.language, final=True, site=screen.address or None)

    return (time.perf_counter() - start) * MILLISECONDS


def judge(case: Case, ran: Sequence[str], asked: Sequence[str]) -> Verdict:
    """Compare what ran with what the case wants. What a model is asked is never wrong by itself."""
    wanted = _without_overtaken([step for step in case.expected if step != (MODEL,)])
    once = [step[0] for step in _without_overtaken([(line,) for line in ran])]
    if len(once) > len(wanted) or not all(same(line, step) for line, step in zip(once, wanted, strict=False)):
        return Verdict.WRONG
    if not case.is_command:
        return Verdict.RIGHT

    return Verdict.RIGHT if len(once) == len(wanted) and not asked else Verdict.ASKED


def _without_overtaken(steps: Sequence[tuple[str, ...]]) -> list[tuple[str, ...]]:
    """The steps with a repeated line said once, and without a page that only leads to the next one of the same site."""
    following = [*steps, ()][1:]

    return [step for step, after in zip(steps, following, strict=True) if step != after and not _leads_to(step, after)]


def _leads_to(step: tuple[str, ...], after: tuple[str, ...]) -> bool:
    return any(line.startswith("open_url ") and later.startswith(line.rstrip('/"') + "/") for line in step
               for later in after)


def _is_early(case: Case, lines: Sequence[Heard]) -> bool:
    before_the_end = [heard.line for heard in lines if heard.moment != "end" and is_action(heard.line)]

    return judge(case, before_the_end, ()) is Verdict.WRONG
