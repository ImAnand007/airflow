from runtime.snapshot import quote_field


def test_escapes_are_exact() -> None:
    assert quote_field('\\ " \n \r \t') == '\\\\ \\" \\n \\r \\t'
    assert quote_field("\x00\x1f\x7f") == "\\x00\\x1f\\x7f"
    assert quote_field("ñ😀") == "ñ😀"


def test_limit_truncates_before_escaping() -> None:
    assert quote_field("ab\ncd", 2) == "ab"
    assert quote_field("ab\ncd", 3) == "ab\\n"
    assert quote_field("ab\ncd", 0) == ""
