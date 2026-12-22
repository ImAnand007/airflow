from __future__ import annotations

# How a model writes a thought at the start of its answer when its server does not take it out, and how it says
# that its turn ended when its server does not stop there.
THOUGHT_MARKS = (("<think>", "</think>"), ("<|channel>thought", "<channel|>"))
END_MARKS = ("<|im_end|>", "<|endoftext|>", "<end_of_turn>", "<turn|>", "<eos>")


class AnswerText:
    """The answer of a streamed reply, without the thought before it or what follows its end mark."""

    def __init__(self) -> None:
        self._held = ""
        self._closing_mark = ""
        self._has_begun = False
        self._has_ended = False

    def feed(self, text: str) -> str:
        """Take a piece of the reply and return the part of the answer it completes."""
        if self._has_ended:
            return ""

        self._held += text
        while not self._has_begun:
            if self._closing_mark and not self._skip_thought():
                return ""
            if not self._closing_mark and not self._open_thought():
                break

        return self._answered() if self._has_begun else ""

    def finish(self) -> str:
        """The answer still held when the stream ends; a thought that never closed is not one."""
        held, self._held = self._held, ""

        return "" if self._closing_mark else held

    def _open_thought(self) -> bool:
        """Whether a thought opens here; the answer begins once it is certain that none does."""
        start = self._held.lstrip()
        for opening, closing in THOUGHT_MARKS:
            if start.startswith(opening):
                self._held, self._closing_mark = start.removeprefix(opening), closing
                return True

        self._has_begun = not any(opening.startswith(start) for opening, _ in THOUGHT_MARKS)

        return False

    def _skip_thought(self) -> bool:
        """Whether the open thought closed; what is kept of it is only what its closing mark may begin with."""
        _, mark, after = self._held.partition(self._closing_mark)
        if not mark:
            self._held = self._held[-len(self._closing_mark):]
            return False

        self._held, self._closing_mark = after, ""

        return True

    def _answered(self) -> str:
        ends = [place for mark in END_MARKS if (place := self._held.find(mark)) >= 0]
        if ends:
            answer, self._held, self._has_ended = self._held[:min(ends)], "", True
            return answer

        kept = max(_length_of_a_start(self._held, mark) for mark in END_MARKS)
        cut = len(self._held) - kept
        answer, self._held = self._held[:cut], self._held[cut:]

        return answer


def _length_of_a_start(text: str, mark: str) -> int:
    """How many characters at the end of the text may be the start of the mark."""
    return next((length for length in range(len(mark) - 1, 0, -1) if text.endswith(mark[:length])), 0)
