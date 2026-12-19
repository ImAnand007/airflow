from runtime import answerevidence, wordchoice
from runtime.actions import Action
from runtime.answerrequest import AnswerRequest, TurnEvidence
from runtime.axtree import Element, Snapshot


def test_a_spanish_recommendation_is_advice_and_never_an_action() -> None:
    request = AnswerRequest('recomendame una palabra para Wordle', 'es')

    assert request.word_advice
    assert request.advice
    assert not request.word_action


def test_an_english_start_with_a_word_is_an_action_and_not_advice() -> None:
    request = AnswerRequest('start Wordle with a good word', 'en')

    assert request.word_action
    assert not request.advice


def test_advice_never_allows_typing_or_pressing_a_word_game() -> None:
    snapshot = Snapshot(app={}, window='Wordle')
    request = AnswerRequest('recomendame una palabra para Wordle', 'es')

    assert not request.allows(Action('type', text='crane'), snapshot)
    assert not request.allows(Action('press', target=1), snapshot)
    assert request.allows(Action('read'), snapshot)


def test_a_first_word_action_allows_a_known_single_word() -> None:
    snapshot = Snapshot(app={}, window='Wordle')
    request = AnswerRequest('start Wordle with a good word', 'en')

    assert request.allows(Action('type', text='crane'), snapshot)

    request.record_word(Action('type', text='crane'), snapshot)

    assert request.allows(Action('key', text='enter'), snapshot)


def test_a_first_word_action_refuses_a_made_up_sequence() -> None:
    snapshot = Snapshot(app={}, window='Wordle')
    request = AnswerRequest('start Wordle with a good word', 'en')

    assert not request.allows(Action('type', text='QATRA'), snapshot)
    assert request.abstention() == wordchoice.refusal('en')


def test_a_first_word_action_refuses_a_letter_at_a_time() -> None:
    snapshot = Snapshot(app={}, window='Wordle')
    request = AnswerRequest('start Wordle with a good word', 'en')

    assert not request.allows(Action('key', text='q'), snapshot)
    assert not request.allows(Action('key', text='delete'), snapshot)


def test_a_submit_or_clear_key_needs_a_validated_word_first() -> None:
    snapshot = Snapshot(app={}, window='Wordle')
    request = AnswerRequest('start Wordle with a good word', 'en')

    assert not request.allows(Action('key', text='enter'), snapshot)
    assert not request.allows(Action('key', text='delete'), snapshot)


def test_a_letter_button_press_is_blocked_and_a_start_control_is_allowed() -> None:
    snapshot = Snapshot(app={}, window='Wordle', elements=[
        Element(1, 'AXButton', 'button', 'Q'),
        Element(2, 'AXButton', 'button', 'Play'),
        Element(3, 'AXButton', 'button', 'Enter'),
    ])
    request = AnswerRequest('start Wordle with a good word', 'en')

    assert not request.allows(Action('press', target=1), snapshot)
    assert request.allows(Action('press', target=2), snapshot)
    assert not request.allows(Action('press', target=3), snapshot)


def test_a_follow_up_typed_word_is_validated_by_the_open_game() -> None:
    snapshot = Snapshot(app={}, window='Wordle')
    request = AnswerRequest('type qatra', 'en')

    assert not request.allows(Action('type', text='qatra'), snapshot)
    assert request.allows(Action('type', text='crane'), snapshot)


def test_a_repeat_of_a_recorded_word_is_rejected() -> None:
    snapshot = Snapshot(app={}, window='Wordle')
    request = AnswerRequest('start Wordle with a starting word', 'en')

    request.record_word(Action('type', text='crane'), snapshot)

    assert not request.allows(Action('type', text='crane'), snapshot)
    assert request.allows(Action('type', text='slate'), snapshot)


def test_the_game_window_language_selects_the_word_list() -> None:
    snapshot = Snapshot(app={}, window='Wordle')
    request = AnswerRequest('empezá Wordle con una buena palabra', 'es')

    assert request.allows(Action('type', text='crane'), snapshot)
    assert not request.allows(Action('type', text='autos'), snapshot)


def test_a_spanish_first_word_allows_the_reported_real_word() -> None:
    snapshot = Snapshot(app={}, window='Wordle en español')
    request = AnswerRequest('empezá Wordle con una buena palabra', 'es')

    assert request.allows(Action('type', text='autos'), snapshot)
    assert not request.allows(Action('type', text='qatra'), snapshot)


def test_an_explicit_play_command_is_not_advice() -> None:
    assert AnswerRequest('Start Wordle with a starting word', 'en').word_action
    assert not AnswerRequest('Start Wordle with a starting word', 'en').advice


def test_a_recommendation_is_still_advice() -> None:
    request = AnswerRequest('Recommend a starting word for Wordle', 'en')

    assert request.word_advice
    assert not request.word_action


def test_the_shape_check_rejects_multi_word_digits_and_the_wrong_length() -> None:
    assert wordchoice.is_single_word('crane', 5)
    assert not wordchoice.is_single_word('crane slate', 5)
    assert not wordchoice.is_single_word('cr4ne', 5)
    assert not wordchoice.is_single_word('cranes', 5)


def test_an_unknown_word_is_not_valid_evidence() -> None:
    assert wordchoice.is_valid_word('crane', 5, 'en')
    assert not wordchoice.is_valid_word('qatra', 5, 'en')


def test_a_repeated_guess_is_a_loop() -> None:
    assert wordchoice.is_repeat('AUTOS', ['autos'])
    assert not wordchoice.is_repeat('punta', ['autos'])
    assert wordchoice.is_repeat('crane', {'slate', 'crane'})


def test_only_a_start_control_is_a_game_start() -> None:
    assert wordchoice.is_start_control('Play', 'en')
    assert not wordchoice.is_start_control('Q', 'en')
    assert not wordchoice.is_start_control('Enter', 'en')
    assert wordchoice.is_start_control('Jugar', 'es')


def test_a_bare_recommended_word_is_advice_when_the_request_asks_for_one() -> None:
    snapshot = Snapshot(app={}, texts=['Tiles: green, yellow'])

    advised = answerevidence.check_answer('crane', snapshot, None, False, 'en', single_word_is_advice=True)
    asserted = answerevidence.check_answer('crane', snapshot, None, False, 'en')

    assert advised.all_facts_backed
    assert not asserted.all_facts_backed


def test_a_bare_word_recommendation_is_returned_as_text() -> None:
    snapshot = Snapshot(app={}, window='Wordle', texts=['verde', 'amarilla'])
    request = AnswerRequest('recomendame una palabra para Wordle', 'es')

    answer = request.answer('crane', snapshot, TurnEvidence([], False, False))

    assert answer == 'crane'


def test_the_session_submits_a_valid_guess_only_after_typing_it() -> None:
    from tests.planning.test_progress import Replay

    session = Replay([["Board"], ["CRANE"], ["CRANE", "Next"]], ['type "crane"', 'key enter', 'done'])
    session.handle("Start Wordle with a good word", "en")

    assert session.ex.lines == ['type "crane"', 'key enter']


def test_the_session_never_replays_a_rejected_guess() -> None:
    from tests.planning.test_progress import Replay

    session = Replay([["Board"], ["Rejected"], ["Empty"]], ['type "crane"', 'key delete', 'type "crane"'])
    session.handle("Start Wordle with a good word", "en")

    assert session.ex.lines == ['type "crane"', 'key delete']
