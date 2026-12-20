from runtime import answerevidence
from runtime.actions import Action
from runtime.answerrequest import AnswerRequest, TurnEvidence
from runtime.axtree import Snapshot


def test_advice_never_allows_typing_or_pressing() -> None:
    snapshot = Snapshot(app={}, window='Workspace')
    request = AnswerRequest('recomendame una palabra para el título', 'es')

    assert not request.allows(Action('type', text='crane'), snapshot)
    assert not request.allows(Action('press', target=1), snapshot)
    assert request.allows(Action('read'), snapshot)


def test_a_bare_recommended_word_is_advice_when_the_request_asks_for_one() -> None:
    snapshot = Snapshot(app={}, texts=['Tiles: green, yellow'])

    advised = answerevidence.check_answer('crane', snapshot, None, False, 'en', single_word_is_advice=True)
    asserted = answerevidence.check_answer('crane', snapshot, None, False, 'en')

    assert advised.all_facts_backed
    assert not asserted.all_facts_backed


def test_a_bare_word_recommendation_is_returned_as_text() -> None:
    snapshot = Snapshot(app={}, window='Workspace', texts=['verde', 'amarilla'])
    request = AnswerRequest('recomendame una palabra para el título', 'es')

    answer = request.answer('crane', snapshot, TurnEvidence([], False, False))

    assert answer == 'crane'


def test_the_session_types_before_submitting() -> None:
    from tests.planning.test_progress import Replay

    session = Replay([["Editor"], ["CRANE"], ["CRANE", "Next"]], ['type "crane"', 'key enter', 'done'])
    session.handle("Type crane and press enter", "en")

    assert session.ex.lines == ['type "crane"', 'key enter']
