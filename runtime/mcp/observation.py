from __future__ import annotations

import base64

from .arguments import only, optional_boolean
from .blocks import ImageBlock, TextBlock, ToolResult
from .facade import Facade


def observe(facade: Facade, arguments: dict) -> ToolResult:
    """Run freefall_observe: the screen as text and, when asked for, its picture."""
    only(arguments, frozenset({"include_picture"}))
    include_picture = optional_boolean(arguments, "include_picture")

    return observation(facade, include_picture)


def observation(facade: Facade, include_picture: bool) -> ToolResult:
    """The screen as text, and its picture when one was asked for and allowed."""
    observed = facade.observe(include_picture)
    blocks: list[TextBlock | ImageBlock] = [TextBlock(observed.text)]

    if observed.picture:
        encoded_picture = base64.b64encode(observed.picture).decode("ascii")
        blocks.append(ImageBlock(encoded_picture, "image/jpeg"))

    return ToolResult(tuple(blocks))
