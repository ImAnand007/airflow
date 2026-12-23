from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache

from . import lang as L
from .pack import _Pack
from .phrases import PhraseIndex
from .playback import TOKEN, ends
from .site_catalog import config
from .spokenpattern import Sequence_, Words, first_words, parse, reach

PAGE, APP = "page", "app"
REMEMBERED_REQUESTS = 256           # the words of one sentence are asked about at every partial and in every rule
OPENS_AN_APP = "@app "
SEARCHES_THE_PAGE = "key cmd+f"
DEFAULT_GROWN_CLOSE_MS = 240.0
_OTHER_PAGE_LINES = frozenset(("tab new", "tab close", "tab next", "tab previous", "key cmd+n", "key cmd+shift+t",
                               "key cmd+shift+w"))


@dataclass(frozen=True)
class Command:
    name: str
    lines: tuple[str, ...]
    page_lines: tuple[str, ...] = ()    # what is done instead with a web page in front
    where: str = ""                     # the only place it is known in: a page or an app
    is_early: bool = False              # may run while the person is still speaking
    needs: str = ""                     # what has to be in front for it (runtime/writtenhere.py)
    player: str = ""                    # the control it is on a page that plays a video and has a key for it
    is_new: bool = False                # makes one more, so "the new window" that is there is not it

    def lines_in(self, is_page: bool) -> tuple[str, ...]:
        """The action lines of this command where it is said, or none where it means nothing."""
        if self.where and self.where != (PAGE if is_page else APP):
            return ()

        return self.page_lines if is_page and self.page_lines else self.lines


@dataclass(frozen=True)
class Heard:
    command: Command | None
    can_become_another: bool            # more words could make it do something else


NOTHING = Heard(None, False)


@dataclass(frozen=True)
class Frame:
    skipped: frozenset[str]             # articles and the like, which say nothing wherever they are
    definite: frozenset[str]            # the articles of what is there already
    openings: PhraseIndex               # courtesy and muttering before a command
    endings: PhraseIndex                # ... and after it

    def kept(self, tokens: Sequence[str]) -> Words:
        """The words that count."""
        return tuple(token for token in tokens if token not in self.skipped)


class CommandWords:
    def __init__(self, said: Sequence[tuple[Command, Sequence_]], frame: Frame) -> None:
        self._frame = frame
        self._find = lru_cache(maxsize=REMEMBERED_REQUESTS)(self._look_for)
        self._by_first_word: dict[str, list[tuple[Command, Sequence_]]] = {}
        for command, sequence in said:
            for word in first_words(sequence):
                self._by_first_word.setdefault(word, []).append((command, sequence))

    def find(self, tokens: Sequence[str]) -> Heard:
        """The command these folded words ask for, whole, with what is said for courtesy around it left out."""
        return self._find(self._frame.kept(tokens), not self._frame.definite.isdisjoint(tokens))

    def _look_for(self, words: Words, is_there: bool) -> Heard:
        for start in self._starts(words):
            heard = self._whole(words[start:], is_there)
            if heard is not NOTHING:
                return heard

        return NOTHING

    def _starts(self, words: Words) -> list[int]:
        """Where the command can begin: a word of courtesy may also be part of it."""
        starts = [0]
        while width := self._frame.openings.width_at(words, starts[-1]):
            starts.append(starts[-1] + width)

        return starts

    def _whole(self, words: Words, is_there: bool) -> Heard:
        if not words:
            return NOTHING

        shorter = [words]
        while haste := ends(list(shorter[-1]), self._frame.endings):
            shorter.append(shorter[-1][:-haste])

        heard = [self._exactly(some, is_there) for some in shorter if some]
        found = next((one for one in heard if one.command is not None), None)

        return found or next((one for one in heard if one.can_become_another), NOTHING)

    def _exactly(self, words: Words, is_there: bool) -> Heard:
        found: Command | None = None
        going_on: set[tuple[str, ...]] = set()
        for command, sequence in self._by_first_word.get(words[0], ()):
            reached = reach(sequence, words)
            if len(words) in reached.ends and not (is_there and command.is_new):
                found = found or command
            if reached.can_go_on:
                going_on.add((command.player, *command.lines))

        return Heard(found, bool(going_on - ({(found.player, *found.lines)} if found else set())))


def grown_close_ms() -> float:
    """The pause that closes words that more words could make another command."""
    return float(config().get("grown_close_ms", DEFAULT_GROWN_CLOSE_MS))


def leaves_the_page(lines: Sequence[str], is_page: bool) -> bool:
    """Whether what is in front after these lines is another page than the one the command was said over."""
    return is_page and not _OTHER_PAGE_LINES.isdisjoint(lines)


def build(pack: _Pack) -> CommandWords:
    """The everyday commands of one language: its own patterns, and the fixed phrases of its recipes."""
    block = L.document(pack.code).get("commands") or {}

    skipped = frozenset(L.fold(str(word)) for word in block.get("skipped") or pack.articles)

    def split(text: str) -> Words:
        return tuple(token for token in TOKEN.findall(L.fold(text)) if token not in skipped)

    clitics = block.get("clitics") or ()
    verbs = {name: with_clitics(forms, clitics) for name, forms in (block.get("verbs") or {}).items()}
    lists = {str(name): _phrases(entries, split) for name, entries in {**(block.get("words") or {}), **verbs}.items()}
    said = [(command, parse(str(pattern), lists, split)) for command in _commands()
            for pattern in (block.get("say") or {}).get(command.name) or ()]
    early = {line for command, _ in said if command.is_early for line in command.lines}
    fixed = [(Command(" ".join(words), lines, is_early=early.issuperset(lines)), parse(" ".join(words), {}, split))
             for words, has_text, lines, _ in pack.recipes if words and lines and not has_text and _is_action(lines)]
    fillers = [" ".join(phrase) for phrase in pack.fillers]
    frame = Frame(skipped, frozenset(pack.definite_articles), PhraseIndex(_phrases([*(block.get("courtesy") or ()), *fillers], split)),
                  PhraseIndex(_phrases([*(block.get("endings") or ()), *fillers], split)))

    return CommandWords([*said, *((command, sequence) for command, sequence in fixed if sequence)], frame)


def with_clitics(forms: Sequence[str], clitics: Sequence[str]) -> list[str]:
    """The forms of a verb, alone and with a pronoun joined to the end ("cerrá", "cerrame", "cerrarla")."""
    joined = [form + clitic for form in forms if " " not in form and not form.endswith("s") for clitic in clitics]

    return [*forms, *joined]


def _is_action(lines: Sequence[str]) -> bool:
    return not any(line.startswith(("answer ", "@")) and not line.startswith(OPENS_AN_APP) for line in lines)


def _phrases(entries: Sequence[str] | None, split: Callable[[str], Words]) -> tuple[Words, ...]:
    said = {split(str(entry)) for entry in entries or ()}

    return tuple(sorted((words for words in said if words), key=len, reverse=True))


def _commands() -> list[Command]:
    described: Mapping[str, Mapping] = config().get("commands") or {}

    return [Command(name, tuple(about.get("do") or ()), tuple(about.get("page") or ()), str(about.get("where") or ""),
                    bool(about.get("early")), str(about.get("needs") or ""), str(about.get("player") or ""),
                    bool(about.get("new")))
            for name, about in described.items()]
