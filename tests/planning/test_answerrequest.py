from collections.abc import Iterator

from runtime.actions import Action
from runtime.answerevidence import check_answer
from runtime.answerlanguage import phrases
from runtime.answerrequest import AnswerRequest, TurnEvidence
from runtime.axtree import Element, Snapshot
from runtime.live import LiveCommand
from runtime.safety import StopFlag, classify
from runtime.session import Report, Session


class FakeExecutor:
    dry_run = True

    def __init__(self) -> None:
        self.stop = StopFlag()

    def run(self, action: Action, snapshot: Snapshot, lang: str) -> None:
        raise AssertionError(action.verb)


class FakePlanner:
    last = None

    def __init__(self, *actions: Action) -> None:
        self.actions = actions

    def plan(self, lang: str, transcript: str, snapshot: Snapshot, history: list[str]) -> Iterator[Action]:
        """Stream a scripted reply without a model."""
        yield from self.actions
        yield Action('done')


class FakeReader:
    def pump(self, seconds: float) -> None:
        """Record the requested wait without touching the event loop."""
        self.wait = seconds


class MemorySession(Session):
    def _write(self, rep: Report) -> None:
        self.report = rep

    def _read_front(self, heard: object) -> Snapshot:
        return Snapshot(app={}, texts=['A: green', 'B: yellow'])

    def _read(self, cloud: bool) -> tuple[str, list[str]]:
        return 'Page text: 42 public repositories', ['42 public repositories']


def _ask(question: str, answer: str, snapshot: Snapshot) -> str:
    session = MemorySession(FakePlanner(Action('answer', text=answer)), FakeExecutor(), None)

    return session.handle(question, 'en', first_snap=snapshot).answer


def test_session_repairs_only_the_unsupported_row() -> None:
    snapshot = Snapshot(app={}, texts=['Price: $20', 'Stock: 5'])

    answer = _ask('What is visible here?', 'The price is $20. Stock is 99.', snapshot)

    assert '$20' in answer and '99' not in answer


def test_general_questions_do_not_require_screen_evidence() -> None:
    answer = 'The country has 50 states.'

    assert _ask('How many states are in the US?', answer, Snapshot(app={})) == answer
    assert _ask('What does the screen say?', answer, Snapshot(app={})) == phrases('en').no_evidence


def test_public_repository_count_needs_matching_scope_and_source() -> None:
    question = 'How many public repositories do I have?'
    snapshot = Snapshot(app={}, texts=['Repositories: 42', 'Public', 'Stars: 8'])

    for answer in ('42', '42 repositories', '42 public repositories', '8 public repositories'):
        assert _ask(question, answer, snapshot) == phrases('en').no_evidence

    check = check_answer('8 public repositories', snapshot, ['Public repositories: 8'], False, 'en')
    assert check.claims[0].evidence_source == 'read'


def test_session_checks_the_read_result_on_the_next_round() -> None:
    planner = FakePlanner(Action('answer', text='42 public repositories'))
    session = MemorySession(planner, FakeExecutor(), FakeReader())

    report = session.handle('How many public repositories?', 'en', first_snap=Snapshot(app={}),
                            first_plan=iter([Action('read')]))

    assert report.answer == '42 public repositories'


def test_each_number_needs_support_even_in_a_long_or_qualified_claim() -> None:
    snapshot = Snapshot(app={}, texts=['3 items', 'Stars: 999'])
    for prefix in ('', 'I suggest ', 'Details ' * 55):
        check = check_answer(prefix + 'There are 3 items costing $999.', snapshot, None, False, 'en')

        assert not check.all_facts_backed


def test_numeric_evidence_keeps_its_label_even_when_a_picture_is_available() -> None:
    snapshot = Snapshot(app={}, texts=['Stars: 128', 'Forks: 54'])

    assert not check_answer('Stars: 54', snapshot, None, True, 'en').all_facts_backed
    assert check_answer('Stars: 128', snapshot, None, True, 'en').claims[0].evidence_source == 'snapshot'


def test_tile_feedback_is_bound_to_the_visible_letter_and_language() -> None:
    snapshot = Snapshot(app={}, elements=[Element(1, 'AXTextField', 'textfield', 'B', value='verde'),
                                          Element(2, 'AXButton', 'button', 'B amarilla', offscreen=True)],
                        texts=['C amarilla'])
    request = AnswerRequest('Sugerime una palabra para Wordle', 'es')
    evidence = TurnEvidence([], False, False)
    answer = 'B está verde. Probá otra palabra.'

    assert request.answer(answer, snapshot, evidence) == answer
    assert request.answer('B está amarilla.', snapshot, evidence) == phrases('es').no_evidence


def test_board_advice_needs_feedback_or_a_picture_on_this_turn() -> None:
    request = AnswerRequest('Suggest a chess move', 'en')
    snapshot = Snapshot(app={}, texts=['Chess', 'Settings'])
    answer = 'Try moving the knight.'

    assert request.answer(answer, snapshot, TurnEvidence([], False, True)) == phrases('en').no_evidence
    assert request.answer(answer, snapshot, TurnEvidence([], True, True)) == answer


def test_live_suggestion_bypasses_fast_actions_and_reaches_the_answer_session() -> None:
    executor = FakeExecutor()
    answer = 'A is green. Try another word.'
    session = MemorySession(FakePlanner(Action('answer', text=answer)), executor, None)
    live = LiveCommand(session, executor, router=object())
    try:
        live.update('Suggest a Wordle guess', 'en', quiet_ms=500)
        report = live.finish('Suggest a Wordle guess', 'en')
    finally:
        live.close()

    assert report.answer == answer and not report.actions


def test_advice_and_drafts_cannot_execute_submission_lines() -> None:
    snapshot = Snapshot(app={}, window='YouTube', elements=[Element(1, 'AXButton', 'button', 'Publish')])
    for question, code in (('Suggest a move', 'en'), ('Write a YouTube comment', 'en'),
                           ('Escribí un comentario sin publicar', 'es')):
        session = MemorySession(FakePlanner(Action('press', target=1)), FakeExecutor(), None)

        report = session.handle(question, code, first_snap=snapshot)

        assert report.answer and not report.actions


def test_reading_a_field_cannot_type_into_it() -> None:
    snapshot = Snapshot(app={'bundle_id': 'com.google.Chrome'}, window='YouTube Studio', elements=[
        Element(1, 'AXTextArea', 'textarea', 'Description', focused=True),
        Element(2, 'AXButton', 'button', 'Publish', in_web=True),
    ])
    for question, code in (('Read the video description', 'en'), ('Leé la descripción del video', 'es')):
        request = AnswerRequest(question, code)

        assert request.inspection and not request.draft
        assert request.allows(Action('scroll', text='down'), snapshot)
        assert not request.allows(Action('focus', target=1), snapshot)
        assert not request.allows(Action('type', text='Typed'), snapshot)
        assert not request.allows(Action('press', target=2), snapshot)
        assert request.abstention() == phrases(code).inspection
        assert request.abstention() != phrases(code).blocked


def test_inspection_stops_the_planner_without_running_a_step() -> None:
    snapshot = Snapshot(app={'bundle_id': 'com.google.Chrome'}, window='YouTube Studio', elements=[
        Element(1, 'AXTextArea', 'textarea', 'Description', focused=True),
    ])
    session = MemorySession(FakePlanner(Action('type', text='Oops')), FakeExecutor(), None)

    report = session.handle('Read the video description', 'en', first_snap=snapshot)

    assert report.answer == phrases('en').inspection and not report.actions


def test_advice_and_inspection_scroll_to_reveal_evidence_but_never_edit() -> None:
    snapshot = Snapshot(app={}, elements=[Element(1, 'AXTextArea', 'textarea', 'Comment')])
    for question in ('Suggest a move', 'Read the comment'):
        request = AnswerRequest(question, 'en')

        assert request.allows(Action('scroll', text='down'), snapshot)
        assert not request.allows(Action('type', text='Draft'), snapshot)


def test_reveal_labels_are_recognized_in_both_languages_for_a_draft() -> None:
    snapshot = Snapshot(app={'bundle_id': 'com.google.Chrome'}, window='YouTube', elements=[
        Element(1, 'AXButton', 'button', 'Agregar un comentario', in_web=True),
        Element(2, 'AXButton', 'button', 'Add a comment…', in_web=True),
    ])

    assert AnswerRequest('Draft a comment', 'en').allows(Action('press', target=1), snapshot)
    assert AnswerRequest('Escribí un comentario', 'es').allows(Action('press', target=2), snapshot)


def test_draft_allows_editor_steps_but_only_separate_publication_reaches_safety() -> None:
    snapshot = Snapshot(app={'bundle_id': 'com.google.Chrome'}, window='YouTube Studio', elements=[
        Element(1, 'AXTextArea', 'textarea', 'Description', focused=True),
        Element(2, 'AXButton', 'button', 'Publish', in_web=True),
        Element(3, 'AXButton', 'button', 'Add a comment…', in_web=True),
    ])
    request = AnswerRequest('Edit the video description', 'en')
    publish = Action('press', target=2)

    assert request.allows(Action('scroll', text='down'), snapshot)
    assert AnswerRequest('Draft a comment', 'en').allows(Action('press', target=3), snapshot)
    assert request.allows(Action('focus', target=1), snapshot)
    assert request.allows(Action('type', text='Draft'), snapshot)
    assert not request.allows(Action('key', text='cmd+enter'), snapshot)
    assert not request.allows(publish, snapshot)
    assert AnswerRequest('Publish the video', 'en').allows(publish, snapshot)
    assert classify(publish, snapshot).kind == 'send'
