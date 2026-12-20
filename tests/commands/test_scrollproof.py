import pytest

from runtime.snapshot import Snapshot
from tests.commands.test_document import COMMAND, Document, run


class NoisyDocument(Document):
    moving = False
    indicator = ""
    delayed = False
    delayed_reads = 0

    def _read_front(self, heard: object) -> Snapshot:
        snapshot = super()._read_front(heard)
        step = len(self.ex.ran)
        if self.delayed and step == 18:
            self.delayed_reads += 1
            if self.delayed_reads == 1:
                snapshot.texts = ["Paragraph 17"]

        snapshot.texts.append(self.indicator.format(step))
        return snapshot


@pytest.mark.parametrize("indicator", ["00:{:02d}", "{}%", "00:{:02d} / 02:30", "☀ {}°", "{}", "▢ {} / 60"])
def test_a_ticking_readout_cannot_prove_that_a_document_scrolled(indicator: str) -> None:
    session = NoisyDocument()
    session.indicator = indicator
    session.max_steps = 8

    report = run(session, COMMAND)

    assert report.error
    assert session.ex.ran == ["scroll down"] * 2


def test_a_stale_paragraph_gets_one_reread_before_another_scroll() -> None:
    session = NoisyDocument()
    session.moving = True
    session.delayed = True
    session.indicator = "{}%"
    session.length = 19

    report = run(session, COMMAND)

    assert not report.error and session.delayed_reads == 2
    assert session.ex.ran == ["scroll down"] * 19
