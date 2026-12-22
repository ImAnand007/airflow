from __future__ import annotations


def _build_escape_table() -> dict[int, str]:
    table = {0x5C: "\\\\", 0x22: '\\"', 0x0A: "\\n", 0x0D: "\\r", 0x09: "\\t"}
    table.update({code: f"\\x{code:02x}" for code in range(32) if code not in table})
    table[127] = "\\x7f"
    return table


_ESCAPE_TABLE = _build_escape_table()


def quote_field(text: str, limit: int | None = None) -> str:
    """One UI string as an escaped quoted token.

    App labels and window titles are untrusted data: a newline or quote in one must not break
    out of the line or look like an instruction of its own when a brain reads it.
    """
    s = str(text or "")
    if limit is not None:
        s = s[:limit]
    return s.translate(_ESCAPE_TABLE)
