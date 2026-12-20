import pytest

from runtime.ax_labels import plain


@pytest.mark.parametrize(("source", "expected"), [
    ("  Page  8\n of\t12 ", "Page 8 of 12"),
    ("\u200ePré\u200ffé\u202arences\u202c", "Préférences"),
    ("\u2066Панель\u2069\t A\ufeff", "Панель A"),
    ("\u2068الملفات\u2069", "الملفات"),
    ("検索\u3000結果", "検索 結果"),
    ("\u200e", ""),
    (None, ""),
    (42, ""),
])
def test_visible_label_normalization_preserves_words_and_removes_directional_marks(
        source: object, expected: str) -> None:
    assert plain(source) == expected
