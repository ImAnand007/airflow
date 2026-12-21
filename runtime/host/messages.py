from __future__ import annotations

MAXIMUM_MESSAGE_BYTES = 1_048_576
INVALID_MESSAGE = "invalid websocket message"
MESSAGE_TOO_LARGE = "websocket message is too large"
INVALID_UTF8 = "websocket message is not valid UTF-8"


def check_text(text: object) -> str:
    """Return the text when it is a string within the message cap, else fail closed."""
    if not isinstance(text, str):
        raise OSError(INVALID_MESSAGE)

    try:
        encoded = text.encode("utf-8")
    except UnicodeEncodeError:
        raise OSError(INVALID_UTF8) from None

    if len(encoded) > MAXIMUM_MESSAGE_BYTES:
        raise OSError(MESSAGE_TOO_LARGE)

    return text


def decode_binary(data: object) -> str:
    """Return strict UTF-8 text from a binary message, else fail closed."""
    if data is None:
        raise OSError(INVALID_MESSAGE)

    try:
        encoded = bytes(data)
    except (TypeError, ValueError):
        raise OSError(INVALID_MESSAGE) from None

    if len(encoded) > MAXIMUM_MESSAGE_BYTES:
        raise OSError(MESSAGE_TOO_LARGE)

    try:
        return encoded.decode("utf-8")
    except UnicodeDecodeError:
        raise OSError(INVALID_UTF8) from None
