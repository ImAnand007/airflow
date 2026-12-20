import pytest

from runtime import wire
from runtime.safety import Risk
from runtime.wire_confirm import WireConfirmer


@pytest.mark.parametrize("raises", [False, True])
def test_confirmation_loses_authority_if_the_connection_breaks_on_close(raises: bool) -> None:
    def send(record: object) -> bool:
        if isinstance(record, wire.ConfirmRequest):
            confirmer.deliver(record.id, True)
            return True
        assert isinstance(record, wire.ConfirmClosed)
        if raises:
            raise wire.WireError("Disconnected")
        return False

    confirmer = WireConfirmer(send, timeout=1)
    assert not confirmer.ask("Remove?", Risk("delete", "item"), "en")
