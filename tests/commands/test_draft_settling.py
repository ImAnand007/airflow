import pytest

from tests.support.ahead_form import TEXT, PaidBrain, form_command


@pytest.mark.parametrize(("is_fresh", "calls"), [(False, 0), (True, 1)])
def test_only_a_new_transcript_can_agree_with_the_one_before(monkeypatch, request, is_fresh, calls):
    command, _, _ = form_command(monkeypatch, request, PaidBrain(("done",)), first_turn=False, enabled=True)

    command.update(TEXT, "en", quiet_ms=0, fresh=True)
    command.update(TEXT, "en", quiet_ms=0, fresh=is_fresh)

    assert command.drafter.calls == calls
