from runtime.answerlanguage import phrases
from runtime.answerrequest import AnswerRequest, TurnEvidence
from runtime.axtree import Snapshot


def _ask(question: str, answer: str, code: str) -> str:
    snapshot = Snapshot(app={})

    return AnswerRequest(question, code).answer(answer, snapshot, TurnEvidence([], False, False))


def _ask_with_visible_text(question: str, answer: str, code: str, text: str) -> str:
    snapshot = Snapshot(app={}, texts=[text])

    return AnswerRequest(question, code).answer(answer, snapshot, TurnEvidence([], False, False))


def test_english_active_document_requests_require_screen_evidence() -> None:
    questions = (
        'What does the current document say?',
        'Summarize the active document',
        'What is in this file?',
        'Read the current file',
        'What does this note say?',
        'What is in the current workspace?',
        'What does the active page show?',
        'What is on the open document?',
        'What does the currently open document say?',
    )

    for question in questions:
        assert _ask(question, 'The report has 12 pages.', 'en') == phrases('en').no_evidence


def test_spanish_active_document_requests_require_screen_evidence() -> None:
    questions = (
        '¿Qué dice el documento actual?',
        'Resumí el documento abierto',
        '¿Qué hay en este archivo?',
        'Leé el archivo actual',
        '¿Qué dice esta nota?',
        '¿Qué hay en el espacio de trabajo actual?',
        '¿Qué muestra la página actual?',
        '¿Qué hay en mi espacio de trabajo?',
    )

    for question in questions:
        assert _ask(question, 'El informe tiene 12 páginas.', 'es') == phrases('es').no_evidence


def test_visible_document_claim_passes_with_screen_evidence() -> None:
    english = _ask_with_visible_text(
        'What does the current document say?', 'The report has 12 pages.', 'en', 'Report: 12 pages',
    )
    spanish = _ask_with_visible_text(
        '¿Qué dice el documento actual?', 'El informe tiene 12 páginas.', 'es', 'Informe: 12 páginas',
    )

    assert english == 'The report has 12 pages.'
    assert spanish == 'El informe tiene 12 páginas.'


def test_general_knowledge_questions_keep_unbacked_answers() -> None:
    questions = (
        ('How many states are in the US?', 'The country has 50 states.', 'en'),
        ('What is a document?', 'The country has 50 states.', 'en'),
        ('How do I open a document in Word?', 'The country has 50 states.', 'en'),
        ('What is a workspace?', 'The country has 50 states.', 'en'),
        ('How do I open document files in Word?', 'The country has 50 states.', 'en'),
        ('¿Cuántos estados tiene Estados Unidos?', 'El país tiene 50 estados.', 'es'),
        ('¿Qué es un documento?', 'El país tiene 50 estados.', 'es'),
        ('¿Cómo abro un documento en Word?', 'El país tiene 50 estados.', 'es'),
        ('¿Qué es un espacio de trabajo?', 'El país tiene 50 estados.', 'es'),
        ('¿Qué es una nota?', 'El país tiene 50 estados.', 'es'),
    )

    for question, answer, code in questions:
        assert _ask(question, answer, code) == answer
