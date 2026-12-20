import pytest

from runtime.actions import Action
from runtime.replanwait import is_same_app_change


@pytest.mark.parametrize("key", ["cmd+h", "command+h", "cmd+q", "command+q", "cmd+tab", "cmd+m"])
def test_a_shortcut_that_can_hide_the_app_cannot_rely_on_its_watch(key: str) -> None:
    assert not is_same_app_change(Action("key", text=key))
