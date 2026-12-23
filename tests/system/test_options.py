from __future__ import annotations

import pytest

from runtime import __main__ as cli


def test_a_language_with_no_pack_is_told_with_the_ones_there_are(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        cli.CommandLine(["--text", "open notes", "--lang", "xx"])

    assert "unknown language 'xx'; one of auto, en, es" in capsys.readouterr().err
