from __future__ import annotations

from typing import Protocol

from .base import (Apps, Audio, Browser, Clipboard, Files, Guards, Input, Permissions, Pixels,
                   ScreenReader, Secrets, Voice)


class Host(Protocol):
    @property
    def screen(self) -> ScreenReader:
        """The accessibility tree and the attributes of its elements."""
        ...

    @property
    def input(self) -> Input:
        """Synthetic keyboard and pointer events."""
        ...

    @property
    def apps(self) -> Apps:
        """Installed apps, resolving and launching them."""
        ...

    @property
    def browser(self) -> Browser:
        """The front browser's page navigation and address."""
        ...

    @property
    def guards(self) -> Guards:
        """The stop key, takeover watcher and secure-input state."""
        ...

    @property
    def pixels(self) -> Pixels:
        """The screen read from its pixels."""
        ...

    @property
    def clipboard(self) -> Clipboard:
        """The system clipboard as plain text."""
        ...

    @property
    def files(self) -> Files:
        """The person's files and folders, by path."""
        ...

    @property
    def permissions(self) -> Permissions:
        """Permission status, requests and settings."""
        ...

    @property
    def secrets(self) -> Secrets:
        """API keys from the environment or the platform secret store."""
        ...

    @property
    def audio(self) -> Audio:
        """Microphone and audio-file streams."""
        ...

    @property
    def voice(self) -> Voice:
        """Spoken replies and realtime audio playback."""
        ...
