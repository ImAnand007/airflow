import pytest

from runtime import axtree
from runtime.actions import parse, parse_line
from runtime.axtree import Element, Snapshot
from runtime.executor import DONE, Result
from runtime.fast import Router
from runtime.live import LiveCommand
from runtime.marks import pointing_actions
from runtime.planner import Call
from runtime.safety import StopFlag
from runtime.session import Session


class Brain:
    """A brain that proposes the lines the test prepares, and nothing of its own."""

    cloud = False

    def __init__(self, lines: str):
        self.lines = lines
        self.calls = []
        self.last = Call()

    def plan(self, lang, transcript, snap, history):
        self.calls.append(transcript)
        yield from parse(self.lines)


class Recorder:
    """An executor that records every line instead of touching the screen."""

    dry_run = True

    def __init__(self):
        self.stop, self.browser, self.last_opened = StopFlag(), None, None
        self.ran = []

    def run(self, action, snap, lang, wait=True):
        self.ran.append(action.line())
        return Result(DONE, action.line())

    def wait_front(self, path, timeout=4.0):
        return True


class Reader:
    def front(self):
        return {"name": "Mail", "bundle_id": "mail", "path": "/Applications/Mail.app"}

    def pump(self, seconds):
        pass


def screen() -> Snapshot:
    return Snapshot(app={"name": "Mail", "bundle_id": "mail", "pid": 1}, elements=[
        Element(1, "AXButton", "button", "Enviar", frame=[10.0, 20.0, 30.0, 40.0]),
        Element(2, "AXButton", "button", "Cancelar", frame=[50.0, 60.0, 70.0, 80.0]),
    ])


def pointed(monkeypatch, said: str, proposed: str) -> tuple[Recorder, Brain]:
    monkeypatch.setattr(axtree, "capture", lambda *args, **kwargs: screen())
    monkeypatch.setattr(Session, "_write", lambda self, report: None)
    router = Router(apps_index=lambda: {}, apps_resolve=lambda name, cutoff=0.72, prefix=True: None)
    brain, executor = Brain(proposed), Recorder()
    session = Session(brain, executor, Reader(), log=lambda *_: None)
    live = LiveCommand(session, executor, router=router, log=lambda *_: None, decide=lambda note: None)
    live.finish(said, "es")
    live.close()
    return executor, brain


def test_a_pointing_request_finds_the_element_and_draws_an_arrow_instead_of_pressing(monkeypatch):
    executor, _ = pointed(monkeypatch, "¿dónde está el botón de exportar?", "press #1\ndone")

    assert executor.ran == ['draw arrow #1 "Enviar"']


def test_a_highlight_word_draws_a_highlight_with_no_label(monkeypatch):
    executor, _ = pointed(monkeypatch, "resaltá el botón de enviar", "press #1\ndone")

    assert executor.ran == ["draw highlight #1"]


def test_typing_keys_and_opening_things_are_dropped(monkeypatch):
    proposed = '\n'.join(['press #1', 'type "hola"', "key cmd+l", 'open_url "https://example.com"',
                          'open_app "Notes"', "open #2", "done"])

    executor, _ = pointed(monkeypatch, "mostrame dónde hago clic para exportar", proposed)

    assert executor.ran == ['draw arrow #1 "Enviar"', 'draw arrow #2 "Cancelar"']
    assert {parse_line(line).verb for line in executor.ran} == {"draw"}


def test_the_planners_marks_and_notes_are_kept_and_its_answer_is_dropped(monkeypatch):
    proposed = '\n'.join(['answer "Listo."', 'draw arrow #1 "1. Exportar"', 'note "Está arriba a la derecha."',
                          "done"])

    executor, _ = pointed(monkeypatch, "mostrame dónde hago clic para exportar", proposed)

    assert executor.ran == ['draw arrow #1 "1. Exportar"', 'note "Está arriba a la derecha."']


def test_a_proposed_line_is_marked_with_the_elements_own_label():
    snap = screen()
    press, open_item, focus = parse("press #1\nopen #2\nfocus #1\n")
    blind = parse('type "x"\nkey cmd+l\nopen_url "https://example.com"\n')

    marked = pointing_actions(press, snap, "arrow") + pointing_actions(open_item, snap, "arrow") \
        + pointing_actions(focus, snap, "arrow")

    assert [action.line() for action in marked] == ['draw arrow #1 "Enviar"', 'draw arrow #2 "Cancelar"',
                                                     'draw arrow #1 "Enviar"']
    for action in blind:
        assert pointing_actions(action, snap, "arrow") == []


@pytest.mark.parametrize("said, shape", [
    ("dónde está el botón para exportar", "arrow"),
    ("mostrame dónde hago clic para compartir", "arrow"),
    ("señalame el botón de enviar", "arrow"),
    ("where is the export button", "arrow"),
    ("show me where to click", "arrow"),
    ("resaltá el botón de enviar", "highlight"),
    ("highlight the send button", "highlight"),
])
def test_the_packs_recognise_a_pointing_request(said, shape):
    router = Router(apps_index=lambda: {}, apps_resolve=lambda name, cutoff=0.72, prefix=True: None)

    assert router.point_shape(said, "es") == shape


@pytest.mark.parametrize("said", ["abrí Safari", "borrá los dibujos", "gracias"])
def test_a_request_that_asks_for_something_else_is_not_a_pointing_request(said):
    router = Router(apps_index=lambda: {}, apps_resolve=lambda name, cutoff=0.72, prefix=True: None)

    assert router.point_shape(said, "es") is None
