from __future__ import annotations

import errno
import os
import sys
from typing import TYPE_CHECKING

import httpx

from . import failuretrace, lang

if TYPE_CHECKING:
    from .service import Service

DOWNLOAD_WARNING_KEY = "speech_download"
UNAVAILABLE_KEY = "speech_unavailable"
NO_SPACE_KEY = "speech_no_space"
UNAVAILABLE_ERRORS = (OSError, httpx.HTTPError)
# The download library tells a network that drops, and a full disk, with a bare RuntimeError.
DOWNLOAD_ERRORS = (*UNAVAILABLE_ERRORS, RuntimeError)


class Unheard:
    """Stands where the speech model would be when it could not be had: typed commands still run."""

    def __init__(self, reason_key: str = UNAVAILABLE_KEY) -> None:
        self.reason_key = reason_key
        self.is_told = False


def load(service: Service, language: str | None = None) -> object:
    """The speech model of the service, or Unheard when it is neither on this Mac nor could be downloaded.

    Args:
        service: The service that listens.
        language: The language to hear, or None for the one the service has.
    """
    import transcription

    expected_errors = DOWNLOAD_ERRORS if transcription.is_download_needed(service.stt) else UNAVAILABLE_ERRORS
    try:
        return service._load_speech(language)
    except expected_errors as error:
        failuretrace.record("speech", error)
        print(f"warning: no speech model: {type(error).__name__}: {error}", file=sys.stderr, flush=True)
        return Unheard(NO_SPACE_KEY if _is_disk_full(error) else UNAVAILABLE_KEY)


def tell_download(service: Service) -> None:
    """Say that the start waits for the public speech model, when it has to come from the network."""
    import transcription

    if transcription.is_download_needed(service.stt):
        service._warn(lang.warning_words(lang.told_in(service.lang), DOWNLOAD_WARNING_KEY))


def can_listen(service: Service) -> bool:
    """Whether there is a speech model to listen with; says why when there is none.

    A failure the person was already told about is tried again: this start is their second attempt.
    """
    if isinstance(service.backend, Unheard) and service.backend.is_told:
        service.backend = load(service)
    if not isinstance(service.backend, Unheard):
        return True

    message = lang.warning_words(lang.told_in(service.lang), service.backend.reason_key)
    service._emit("error", {"message": message})
    service.backend.is_told = True

    return False


def _is_disk_full(error: Exception) -> bool:
    return getattr(error, "errno", None) == errno.ENOSPC or os.strerror(errno.ENOSPC) in str(error)
