from __future__ import annotations

import threading

from . import failuretrace
from .audio_stop import StopMark, authorize_stop, capture_stop
from .hush import is_named_stop, is_stop_phrase

_NO_OWNER = object()


class CommandOwner:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._owner: object = _NO_OWNER

    def try_acquire(self, token: object) -> bool:
        """Take exclusive ownership for `token` when no other token owns the command.

        Args:
            token: Identity of the owner that asks for the command.

        Returns:
            True when `token` owns the command after the call, False when another token holds it.
        """
        with self._lock:
            if self._owner is not _NO_OWNER and self._owner is not token:
                return False
            self._owner = token
            return True

    def release(self, token: object) -> None:
        """Give up ownership only when `token` is the current owner."""
        with self._lock:
            if self._owner is token:
                self._owner = _NO_OWNER


class VoiceLease:
    def __init__(self, live: object) -> None:
        self._live = live
        self._owner = getattr(live, "command_owner", None)
        self._token: object | None = None
        self._origin: object = None
        self._has_stream = False
        self._is_pointing = False
        self._is_accepted = False

    def acquire(self) -> bool:
        """Take the command for this utterance before clearing stop or starting `live`."""
        if self._owner is not None:
            token = object()
            if not self._owner.try_acquire(token):
                return False
            self._token = token

        self._is_accepted = True
        try:
            self._begin_pointing()
        except BaseException:
            self._reset()
            raise

        return True

    def may_begin(self, heard_after: StopMark | None) -> bool:
        """Clear the stop from before this utterance, releasing the command when a newer one came.

        Args:
            heard_after: The stop state when the utterance began, None for the one of now.

        Raises:
            Exception: when the stop cannot be cleared, so that nothing begins under it.
        """
        stop = self._live.ex.stop
        try:
            if authorize_stop(stop, heard_after or capture_stop(stop)):
                return True
        except BaseException:
            self.abandon(False)
            raise

        self.finish()

        return False

    def stop_other_command(self, text: str, is_addressed: bool) -> None:
        """Stop the typed command that kept this utterance out, when a stop phrase was said to the agent."""
        is_stop = is_stop_phrase if is_addressed else is_named_stop
        if self._owner is None or not is_stop(text):
            return

        token = object()
        if self._owner.try_acquire(token):
            self._owner.release(token)
            return

        self._live.ex.stop.set()

    def stream_started(self, origin: object) -> None:
        """Remember when the stream began and read the pointer from it when allowed."""
        self._has_stream = True
        self._origin = origin
        self._begin_pointing()

    def hear(self, update: object) -> None:
        """Keep a decode for pointing only while this utterance started the pointer read."""
        if update is not None and self._is_pointing:
            self._live.pointing.hear(update)

    def cancel(self, has_failed: bool = False) -> None:
        """Cancel the live command while still owning it, say when it broke, then release in every case."""
        if not self._is_accepted:
            return

        failure: BaseException | None = None
        try:
            self._live.cancel()
            if has_failed:
                self._live.notify("state", value="idle", failed=True)
        except BaseException as error:
            failure = error

        try:
            self.finish()
        except BaseException:
            if failure is None:
                raise

        if failure is not None:
            raise failure

    def drop(self, failure: Exception) -> None:
        """Give up a sentence a step of which failed and tell it, stopping all that acts when even giving up fails."""
        try:
            self.cancel()
        except Exception:  # noqa: BLE001  the failure that is told is the first one, and nothing goes on acting
            self._live.ex.stop.set()

        failuretrace.record("listening", failure)
        self._live.notify("error", message=f"{type(failure).__name__}: {failure}")

    def finish(self) -> None:
        """End pointing and release the command on every exit from an utterance."""
        try:
            self._end_pointing()
        finally:
            self._reset()

    def abandon(self, is_started: bool) -> None:
        """Release after a failed start without hiding the failure that caused it."""
        try:
            if is_started:
                self.cancel()
            else:
                self.finish()
        except BaseException:  # noqa: BLE001  the original failure must not be masked
            pass

    def _begin_pointing(self) -> None:
        if not self._is_accepted or not self._has_stream or self._is_pointing:
            return

        self._live.pointing.begin(self._origin)
        self._is_pointing = True

    def _end_pointing(self) -> None:
        if not self._is_pointing:
            return

        self._is_pointing = False
        self._live.pointing.end()

    def _reset(self) -> None:
        self._is_accepted = False
        self._has_stream = False
        self._origin = None
        self._is_pointing = False
        token, self._token = self._token, None
        if self._owner is not None and token is not None:
            self._owner.release(token)
