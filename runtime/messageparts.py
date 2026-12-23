from __future__ import annotations

CACHE_CONTROL = {"type": "ephemeral"}

Part = dict[str, object]
Content = str | list[Part]


def cacheable_block(text: str) -> Part:
    """A piece of a message that later requests repeat, marked for the cache of the vendor."""
    return {"type": "text", "text": text, "cache_control": CACHE_CONTROL}


def with_standing(standing: str, said: str) -> Content:
    """A message whose first part, when it has one, is alike in every turn of a task."""
    return [cacheable_block(standing), *_parts(said)] if standing else said


def with_picture(messages: list[dict[str, object]], picture: str) -> list[dict[str, object]]:
    """The messages with a picture after the text of the last one."""
    content = [*_parts(messages[-1]["content"]), {"type": "image_url", "image_url": {"url": picture}}]

    return [*messages[:-1], {"role": "user", "content": content}]


def _parts(content: Content) -> list[Part]:
    return [{"type": "text", "text": content}] if isinstance(content, str) else content
