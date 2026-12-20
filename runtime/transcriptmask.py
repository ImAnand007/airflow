from __future__ import annotations

import re

HIDDEN_TEXT = "•••"
_SECRET_PLACEHOLDER = re.compile(r"\{secret\.\d+\}")


def mask_transcript(text: str, lang: str, is_secure_input: bool) -> str:
    """Hide spoken secrets and secret placeholders; hide everything while a secure field has input.

    Args:
        text: Words to show for one transcript.
        lang: Language code used to find the words that introduce a secret.
        is_secure_input: Whether secure event input is active.

    Returns:
        The text safe to show, or the hidden placeholder when masking fails.
    """
    if not text:
        return text
    if is_secure_input:
        return HIDDEN_TEXT
    try:
        from . import me
        shown, _said = me.mask_secrets(text, lang)
        return _SECRET_PLACEHOLDER.sub(HIDDEN_TEXT, shown)
    except Exception:  # noqa: BLE001  fail closed: unmasked speech never reaches a listener
        return HIDDEN_TEXT
