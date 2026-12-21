from runtime.actions import Action
from runtime.answerrequest import AnswerRequest
from runtime.axtree import Snapshot


def test_advice_never_allows_typing_or_pressing() -> None:
    snapshot = Snapshot(app={}, window='Workspace')
    request = AnswerRequest('recomendame una palabra para el título', 'es')

    assert not request.allows(Action('type', text='crane'), snapshot)
    assert not request.allows(Action('press', target=1), snapshot)
    assert request.allows(Action('read'), snapshot)


def test_the_session_types_before_submitting() -> None:
    from tests.planning.test_progress import Replay

    session = Replay([["Editor"], ["CRANE"], ["CRANE", "Next"]], ['type "crane"', 'key enter', 'done'])
    session.handle("Type crane and press enter", "en")

    assert session.ex.lines == ['type "crane"', 'key enter']
