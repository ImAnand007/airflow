from __future__ import annotations

from .. import lang, privacy
from ..redaction.secret_tokens import has_placeholder
from ..redaction.spoken_secrets import mask_secrets


def refuse_sensitive(label: str, text: str) -> None:
    """Raise ValueError when the text holds sensitive content, a credential or a placeholder."""
    if has_placeholder(text) or privacy.is_sensitive_text(text) or _announces_credential(text):
        raise ValueError(f"{label} looks like a secret or credential")


def _announces_credential(text: str) -> bool:
    return any(mask_secrets(text, code)[0] != text for code in lang.available())
