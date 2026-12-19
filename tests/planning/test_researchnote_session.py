from __future__ import annotations

import pytest

from runtime.actions import Action, parse
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, Result
from runtime.planner import Call
from runtime.safety import StopFlag
from runtime.session import FrontContext, Report, Session

CHROME_APP = {"name": "Google Chrome", "bundle_id": "com.google.Chrome", "pid": 3}
NOTES_APP = {"name": "Notes", "bundle_id": "com.apple.Notes", "pid": 4}
PAGE_URL = "https://example.com/bread"
COMMANDS = (
    ("en", "search the web for bread instructions and write them in this note in Apple Notes"),
    ("es", "buscá en la web instrucciones para hacer pan y escribilas en esta nota en Apple Notes"),
)
PAGE_TEXT = {
    "en": (
        "Mix 500 grams of flour with 300 milliliters of water. Add salt and yeast, knead for ten minutes, "
        "let it rise until doubled, then bake at 220 degrees for thirty-five minutes."
    ),
    "es": (
        "Mezclá 500 gramos de harina con 300 mililitros de agua. Agregá sal y levadura, amasá durante diez "
        "minutos, dejá leudar hasta que duplique y horneá a 220 grados durante treinta y cinco minutos."
    ),
}
TITLE = {"en": "Bread", "es": "Pan"}
CONTENT = {"en": "knead for ten minutes", "es": "amasá durante diez minutos"}
FULL_NOTE = {
    "en": "Bread\\nMix 500 grams of flour with 300 milliliters of water.\\nAdd salt and yeast, knead for ten "
          "minutes, let it rise until doubled, then bake at 220 degrees for thirty-five minutes.\\n"
          "Source: https://example.com/bread",
    "es": "Pan\\nMezclá 500 gramos de harina con 300 mililitros de agua.\\nAgregá sal y levadura, amasá durante "
          "diez minutos, dejá leudar hasta que duplique y horneá a 220 grados durante treinta y cinco minutos.\\n"
          "Fuente: https://example.com/bread",
}


class CloudPlanner:
    cloud = True
    sees_content = True

    def __init__(self, replies: list[str | list[Action]]) -> None:
        self.replies = list(replies)
        self.histories: list[list[str]] = []
        self.given: list[list[str]] = []
        self.last = Call(provider="fake", model="fake")

    def plan(self, lang: str, transcript: str, snap: Snapshot, history: list[str],
             notes: list[str] | None = None) -> list[Action]:
        self.histories.append(list(history))
        self.given.append(list(notes or []))
        self.last = Call(provider="fake", model="fake")
        reply = self.replies.pop(0) if self.replies else "done"

        return parse(reply) if isinstance(reply, str) else reply


class Recorder:
    dry_run = False

    def __init__(self) -> None:
        self.stop = StopFlag()
        self.ran: list[Action] = []

    def run(self, action: Action, snap: Snapshot, lang: str, wait: bool = True) -> Result:
        self.ran.append(action)

        return Result(DONE, action.line())


class Reader:
    def __init__(self, page_text: str) -> None:
        self.front_app: dict[str, object] = CHROME_APP
        self.page_text = page_text
        self.editor_text = ""
        self.initial_text = ""
        self.selected = ""
        self.ax = self

    def attr_raw(self, handle: str, name: str) -> object:
        assert handle == "editor"
        return {"AXValue": self.editor_text, "AXSelectedText": self.selected,
                "AXSelectedTextRange": (len(self.editor_text), 0)}[name]

    def front(self) -> dict[str, object]:
        return self.front_app

    def pump(self, seconds: float) -> None:
        return None

    def window(self, pid: int, limits: object) -> tuple[dict[str, object], dict[str, object]]:
        if self.front_app["bundle_id"] == NOTES_APP["bundle_id"]:
            tree: dict[str, object] = {"role": "AXWindow", "children": [
                {"role": "AXTextArea", "title": "Note", "value": self.editor_text, "focused": True},
            ]}

            return {"title": "Notes", "tree": tree, "focused": None}, {}
        tree = {"role": "AXWindow", "children": [
            {"role": "AXWebArea", "url": PAGE_URL, "children": [
                {"role": "AXStaticText", "value": self.page_text},
            ]},
        ]}

        return {"title": "Bread instructions", "tree": tree, "focused": None}, {}


class ResearchSession(Session):
    def __init__(self, planner: CloudPlanner, reader: Reader, *, hide_body: bool = False) -> None:
        self.hands = Recorder()
        super().__init__(planner, self.hands, reader, max_rounds=8, settle_s=0,
                         log=lambda *_: None, watch_factory=lambda: None)
        self.hide_body = hide_body

    def _read_front(self, heard: object) -> Snapshot:
        if not any(action.verb == "open_app" and action.text == "Notes" for action in self.hands.ran):
            self.reader.front_app = CHROME_APP
            return Snapshot(app=CHROME_APP, window="Bread instructions", texts=[self.reader.page_text],
                            elements=[Element(1, "AXLink", "link", "Bread instructions", handle="link")])

        self.reader.front_app = NOTES_APP
        body = self.reader.initial_text + self._editor_body()
        self.reader.editor_text = body
        elements = [Element(1, "AXTextArea", "textarea", "Note", focused=True, value=body[:80], handle="editor")]

        return Snapshot(app=NOTES_APP, window="Notes", elements=elements, texts=[body] if body else [])

    def _editor_body(self) -> str:
        if self.hide_body:
            return ""
        typed = [action for action in self.hands.ran if action.verb == "type" and action.text]
        if not typed:
            return ""

        return typed[-1].text or ""

    def _front_url(self) -> str | None:
        return PAGE_URL if self.reader.front_app["bundle_id"] == CHROME_APP["bundle_id"] else None

    def _where(self, snap: Snapshot, cloud: bool, front: FrontContext | None = None) -> str:
        return ""

    def _write(self, report: Report) -> None:
        return None


def is_full_note(action: Action, lang: str) -> bool:
    if action.verb != "type" or not action.text:
        return False

    text = action.text.replace("\\n", "\n")

    return CONTENT[lang] in text and TITLE[lang] in text


@pytest.mark.parametrize(("lang", "transcript"), COMMANDS)
def test_a_research_note_finishes_only_after_its_full_sourced_body_is_shown(lang: str, transcript: str) -> None:
    full = Action("type", text=FULL_NOTE[lang])
    planner = CloudPlanner([
        "read",
        'open_app "Notes"',
        f'type "{TITLE[lang]}"',
        f'answer "{TITLE[lang]}"\ndone',
        [full, Action("done")],
    ])
    session = ResearchSession(planner, Reader(PAGE_TEXT[lang]))

    report = session.handle(transcript, lang)

    assert report.finished and not report.error
    assert len([action for action in session.hands.ran if is_full_note(action, lang)]) == 1
    assert len(planner.histories) >= 5
    assert any(PAGE_TEXT[lang] in "\n".join(notes) for notes in planner.given)


@pytest.mark.parametrize(("lang", "transcript"), COMMANDS)
def test_repeating_a_short_title_never_finishes_the_research_note(lang: str, transcript: str) -> None:
    title_reply = f'type "{TITLE[lang]}"\ndone'
    planner = CloudPlanner(["read", 'open_app "Notes"', title_reply, title_reply, title_reply, title_reply])
    session = ResearchSession(planner, Reader(PAGE_TEXT[lang]))

    report = session.handle(transcript, lang)

    assert not report.finished
    assert not any(is_full_note(action, lang) for action in session.hands.ran)


@pytest.mark.parametrize(("lang", "transcript"), COMMANDS)
def test_an_unverified_note_write_is_not_typed_a_second_time(lang: str, transcript: str) -> None:
    full_reply = [Action("type", text=FULL_NOTE[lang]), Action("done")]
    planner = CloudPlanner(["read", 'open_app "Notes"', full_reply, full_reply, full_reply])
    session = ResearchSession(planner, Reader(PAGE_TEXT[lang]), hide_body=True)

    report = session.handle(transcript, lang)

    assert not report.finished
    assert len([action for action in session.hands.ran if action.verb == "type"]) == 1


RECIPE = (
    "Mezclá 500 g de harina con 300 ml de agua y la levadura. Amasá y dejá reposar. "
    "Estirá la masa, agregá tomate y queso y horneá a 220 grados hasta dorar."
)
RECIPE_REQUEST = "busquemos una receta de una pizza y la escribamos en estas notas"


@pytest.mark.parametrize("blind", [True, False])
def test_public_search_then_append_at_the_end_of_an_existing_note(tmp_path, blind: bool) -> None:
    from runtime import preferences

    reader = Reader(RECIPE)
    reader.initial_text = "Ideas para la cena\n" + "Texto anterior. " * 30
    planner = CloudPlanner([
        'open_url "https://example.com/search?q=pizza"',
        "read",
        'open_app "Notes"',
        'type "Pizza"\ndone',
        'answer "Listo"\ndone',
        'type "Pizza\\n' + RECIPE + '"\ndone',
    ])
    session = ResearchSession(planner, reader)
    preferences.save(preferences.Preferences(browser_commands=blind), str(tmp_path / "settings.json"))
    try:
        report = session.handle(RECIPE_REQUEST, "es", browser_command=blind)
    finally:
        preferences.reset()

    assert report.finished and not report.error and not report.answer
    assert [action.verb for action in session.hands.ran] == ["open_url", "open_app", "type"]
    assert reader.editor_text == reader.initial_text + "\nPizza\n" + RECIPE


def test_a_selection_stops_research_before_any_note_text_is_replaced() -> None:
    reader = Reader(RECIPE)
    reader.initial_text = reader.selected = "Texto anterior"
    planner = CloudPlanner(["read", 'open_app "Notes"', 'type "' + RECIPE + '"'])
    session = ResearchSession(planner, reader)

    report = session.handle(RECIPE_REQUEST, "es")

    assert not report.finished and report.error
    assert reader.editor_text == reader.initial_text
    assert [action.verb for action in session.hands.ran] == ["open_app"]
