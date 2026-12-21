"""Raw attribute values as the host hands them over, so a fake models the real Mac.

A container is a walkable, countable, indexable value that is not a list, and a frame is an opaque
value read only through `attr`. See `vendor/opendive/mac/ax.py` and the brief in `AGENTS.md`.
"""


class HostArray:
    """An array as a host hands it over: walkable, countable and indexable, and not a list."""

    def __init__(self, items: list) -> None:
        self._items = items

    def __iter__(self):
        return iter(self._items)

    def __len__(self) -> int:
        return len(self._items)

    def __getitem__(self, index):
        return self._items[index]


class HostValue:
    """A frame as a host hands it over raw: an opaque value, read only through `attr`."""
