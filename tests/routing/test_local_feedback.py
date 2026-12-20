from datetime import datetime

import pytest

from runtime import describe, lang, marks
from runtime.fast import Router
from transcription.langid import detect

LANGUAGES = lang.available()


@pytest.mark.parametrize("code", LANGUAGES)
def test_clock_questions_work_locally(code: str) -> None:
    now = datetime(2026, 12, 21, 13, 34)
    question = lang.load(code).fast["replies"][3]["say"][0]
    answer = marks.reply_line(question, code, now)

    assert answer and "13" in answer and "34" in answer


@pytest.mark.parametrize("code", LANGUAGES)
def test_action_feedback_names_the_target_but_does_not_repeat_dictation(code: str) -> None:
    feedback = describe.line_description('open_app "Aurora"', code)
    typing = describe.line_description('type "Private text"', code)

    assert feedback and "Aurora" in feedback
    assert typing and "Private text" not in typing


@pytest.mark.parametrize("code", LANGUAGES)
def test_automatic_window_position_in_every_pack(code: str) -> None:
    request = lang.load(code).fast["window_words"]["left"][0]
    router = Router(apps_index=lambda: {}, apps_resolve=lambda *args, **kwargs: None, is_folder=lambda path: False)
    steps = router.parse(request, detect(request, default="en"), final=True)

    assert [step.line for step in steps] == ["window left"]
