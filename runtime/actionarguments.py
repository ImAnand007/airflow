from __future__ import annotations

from .files.words import TEXTS

# The lines that end after their verb.
BARE_VERBS = frozenset(("done", "wait", "back", "forward", "read", "erase", "look", "long"))


def refusal(verb: str, target: int | None, text: str | None, shape: str | None) -> str:
    """Why these arguments do not make a line of this verb, or an empty text.

    Args:
        verb: One whose line has no other shape than a target, a quoted text and a shape to draw.
        target: The element the line names.
        text: What it quotes.
        shape: What it draws.
    """
    if shape and verb != "draw":
        return "unexpected shape in"
    if verb in ("open_app", "open_path", "save", "confirm", "answer"):
        return "" if text and target is None else f"{verb} needs one quoted argument:"
    if verb == "copy":
        # Plain `copy` copies the selection; otherwise exactly one of a #N or a text.
        if target is not None and text is not None:
            return "copy takes #N or one quoted text, not both:"
        return "copy needs a text or #N:" if text == "" else ""
    if verb == "paste":
        return "" if text is None else "paste takes no text:"
    if verb == "copy_page":
        return "" if target is None and text is None else "copy_page takes nothing:"
    if verb in ("open", "focus", "menu", "press"):
        return "" if target is not None and text is None else f"{verb} needs #N:"
    if verb in ("select_text", "note", "remember"):
        return "" if text else f"{verb} needs a quoted text:"
    if verb == "type":
        return "" if text is not None else "type needs a quoted text:"
    if verb == "draw":
        return "" if shape is not None and target is not None else "draw needs a shape and #N:"

    return _of_an_exact_line(verb, target, text)


def _of_an_exact_line(verb: str, target: int | None, text: str | None) -> str:
    """The same for a verb whose good lines were read before this, by their exact shape, or have no argument."""
    if verb in ("run", "again"):
        return f"{verb} needs quoted values and nothing else:"
    if verb in ("drag", "steer", "place", "aim", "hit"):
        return ("drag needs #A #B, #A dx dy or #A x1 y1 x2 y2, steer or hit #A x y, place #A x turns, "
                "aim #A x y x y:")
    if verb in TEXTS:
        return f"{verb} takes {TEXTS[verb]} quoted:"
    if verb in BARE_VERBS and (target is not None or (text is not None and verb != "wait")):
        return f"{verb} takes no arguments:"     # `wait "what"`: stay until it happens

    return ""
