from __future__ import annotations

from collections import Counter
from pathlib import Path

import pytest
import yaml

from runtime import lang


@pytest.mark.parametrize("language", lang.available())
def test_no_block_of_a_language_pack_is_written_twice(language: str) -> None:
    pack = yaml.compose(Path(lang.LANG_DIR, f"{language}.yaml").read_text())
    names = Counter(key.value for key, _ in pack.value)

    assert [name for name, count in names.items() if count > 1] == []
