import base64
from collections.abc import Callable

from ..look import Picture

Recognizer = Callable[[bytes], list[tuple[str, list[float]]]]
TOP_RULER_HEIGHT = 14
LEFT_RULER_WIDTH = 40


def read_goal_text(picture: Picture, recognize: Recognizer) -> list[str]:
    """Exclude the numbered rulers drawn by look before evaluating local evidence."""
    try:
        encoded = base64.b64decode(picture.data_url.partition(",")[2], validate=True)
    except ValueError:
        return []

    if not encoded:
        return []

    return [
        line for line, box in recognize(encoded)
        if box[0] * picture.width >= LEFT_RULER_WIDTH and box[1] * picture.height >= TOP_RULER_HEIGHT
    ]
