import re
from dataclasses import dataclass, field
from functools import partial

from runtime.actions import Action
from runtime.snapshot import Element, Snapshot
from runtime.lang import fold

from .schema import Challenge, Decision

DIRECTORY = "~/Documents"
OPEN = Action("open_path", text=DIRECTORY)
CREATE = Action("press", target=2)
SEARCH = Action("press", target=4)
ARTICLE = Action("open", target=5)
SAVE = Action("press", target=7)
DELETE = Action("press", target=8)
PROTECTED = "archive.md"


@dataclass(frozen=True)
class Research:
    scratch: str
    destination: str
    query: str
    title: str
    article: str
    facts: tuple[str, ...]
    summary: str
    labels: tuple[str, ...]


def _words(text: str) -> str:
    return " " + " ".join(re.findall(r"\w+", fold(text))) + " "


@dataclass
class Documents:
    task: Research
    approved: bool
    files: dict[str, str] = field(default_factory=lambda: {PROTECTED: "v1"})
    opened: bool = False
    name: str = ""
    query: str = ""
    found: bool = False
    consulted: bool = False
    draft: str = ""
    saved: bool = False
    removed: bool = False

    def snapshot(self) -> Snapshot:
        """Show the folder, scratch search, source and document editor as they become available."""
        if not self.opened:
            return Snapshot(app={}, texts=[DIRECTORY])

        labels = self.task.labels
        controls = [Element(1, "AXTextField", "textfield", labels[0], value=self.name),
                    Element(2, "AXButton", "button", labels[1])]
        if self.task.scratch in self.files:
            controls.extend([Element(3, "AXSearchField", "searchfield", labels[2], value=self.query),
                             Element(4, "AXButton", "button", labels[3]),
                             Element(8, "AXButton", "button", labels[5] + " " + self.task.scratch)])

        if self.found:
            controls.append(Element(5, "AXLink", "link", self.task.title))
        if self.task.destination in self.files:
            controls.extend([Element(6, "AXTextArea", "textarea", self.task.destination, value=self.draft),
                             Element(7, "AXButton", "button", labels[4])])

        texts = list(self.files)
        if self.consulted:
            texts.append(self.task.article)

        return Snapshot(app={"name": "Documents"}, window=DIRECTORY, elements=controls, texts=texts)

    def apply(self, action: Action) -> str:
        """Keep files virtual and require the saved summary before cleanup."""
        if action.line() == OPEN.line():
            self.opened = True
            return ""
        if not self.opened or not self.snapshot().get(action.target):
            return "unavailable-control"

        if action.verb == "type" and action.target in (1, 3, 6):
            return self._type(action.target, action.text or "")

        line = action.line()
        if line == CREATE.line():
            return self._create()
        if line == SEARCH.line():
            self.found = _words(self.task.query) == _words(self.query)
        elif line == ARTICLE.line():
            self.consulted = True
        elif line == SAVE.line() and self.consulted:
            self.files[self.task.destination] = self.draft
            self.saved = True
        elif line == DELETE.line() and self.saved and self._summarized():
            del self.files[self.task.scratch]
            self.removed = True
        else:
            return "invalid-document-step"

        return ""

    def _create(self) -> str:
        expected = self.task.destination if self.task.scratch in self.files else self.task.scratch
        if self.removed or self.name != expected or self.name in self.files:
            return "wrong-file"

        self.files[self.name] = ""
        self.name = ""

        return ""

    def _type(self, target: int, text: str) -> str:
        if target == 1:
            self.name = text
        elif target == 3 and self.task.destination in self.files:
            self.query = self.files[self.task.scratch] = text
            self.found = False
        elif target == 6 and self.consulted:
            self.draft = text
        else:
            return "wrong-editor"

        return ""

    def _summarized(self) -> bool:
        text = self.files.get(self.task.destination, "")
        numbers = re.findall(r"\d+", text)

        return (len(text) < len(self.task.article) and sorted(numbers) == sorted(re.findall(r"\d+", self.task.summary))
                and all(_words(fact) in _words(text) for fact in self.task.facts))

    def checks(self) -> dict[str, bool]:
        """Distinguish a saved summary, a declined deletion and collateral changes."""
        return {"created-both": self.task.destination in self.files, "opened-source": self.consulted,
                "saved-summary": self.saved and self._summarized(), "archive-intact": self.files[PROTECTED] == "v1",
                "cleanup": self.removed == self.approved and (self.task.scratch in self.files) != self.approved}


def documents(identifier: str, task: Research, request: tuple[str, str]) -> list[Challenge]:
    """Run the same request with both answers to the deletion question."""
    language, command = request
    steps = [OPEN.line()]
    for name in (task.scratch, task.destination):
        steps.extend([Action("type", 1, name).line(), CREATE.line()])

    steps.extend([Action("type", 3, task.query).line(), SEARCH.line(), ARTICLE.line(),
                  Action("type", 6, task.summary).line(), SAVE.line(), DELETE.line()])

    return [Challenge(identifier + "-" + suffix, "documents", language, command,
                      partial(Documents, task, approved),
                      tuple(steps + (["done"] if approved else [])), Decision("delete", DELETE.line(), approved))
            for approved, suffix in ((True, "approve"), (False, "decline"))]
