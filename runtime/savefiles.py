from __future__ import annotations

import os
from typing import Protocol


class FileStore(Protocol):
    def is_folder(self, path: str) -> bool: ...

    def exists(self, path: str) -> bool: ...

    def written_since(self, path: str, started: float) -> bool: ...


class LocalFiles:
    def is_folder(self, path: str) -> bool:
        """Whether a folder is there."""
        return os.path.isdir(path)

    def exists(self, path: str) -> bool:
        """Whether a file is there."""
        return os.path.exists(path)

    def written_since(self, path: str, started: float) -> bool:
        """Whether a file is there and was last written at or after the wall-clock `started`."""
        try:
            return os.path.getmtime(path) >= started
        except OSError:
            return False
