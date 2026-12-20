import pytest

from runtime.actions import Action
from runtime.answerrequest import AnswerRequest
from runtime.fast import BRAIN, Router
from runtime.snapshot import Snapshot


@pytest.mark.parametrize(("code", "text"), [
    ("en", "play chess"), ("en", "play a game of dominoes"), ("es", "jugá al dominó"), ("es", "jugar al go"),
])
def test_play_without_media_evidence_does_not_launch_a_video_search(code: str, text: str) -> None:
    router = Router(apps_index=lambda: {})
    step, = router.parse(text, code, final=True)

    assert step.status == BRAIN and not step.line


def test_a_window_title_cannot_restrict_the_users_vocabulary() -> None:
    command = AnswerRequest("type violet", "en")
    assert command.allows(Action("type", text="violet"), Snapshot(app={}, window="Wordle"))


@pytest.mark.parametrize(("code", "text", "name"), [
    ("es", "creá una nota", "notas"),
    ("en", "new voice memo", "voice memos"),
    ("en", "what is 2 plus 2 in the calculator", "calculator"),
])
def test_requested_application_comes_from_the_installed_inventory(code: str, text: str, name: str) -> None:
    router = Router(apps_index=lambda: {name: "/Applications/Custom.app"})
    step, = router.parse(text, code, final=True)
    assert step.recipe[0] == 'open_app "Custom"'

    missing, = Router(apps_index=lambda: {}).parse(text, code, final=True)
    assert missing.status == BRAIN and not missing.recipe
