from __future__ import annotations

from typing import TYPE_CHECKING

import httpx

from . import lang

if TYPE_CHECKING:
    from .service import Service

DOWNLOAD_WARNING_KEY = "speech_download"
UNAVAILABLE_KEY = "speech_unavailable"
UNAVAILABLE_ERRORS = (OSError, httpx.HTTPError)


class Unheard:
    """Stands where the speech model would be when it could not be had: typed commands still run."""


def load(service: Service) -> object:
    """The speech model of the service, or Unheard when it is neither on this Mac nor could be downloaded."""
    try:
        return service._load_speech()
    except UNAVAILABLE_ERRORS:
        return Unheard()


def tell_download(service: Service) -> None:
    """Say that the start waits for the public speech model, when it has to come from the network."""
    import transcription

    if transcription.is_download_needed(service.stt):
        service._warn(lang.warning_words(lang.told_in(service.lang), DOWNLOAD_WARNING_KEY))


def can_listen(service: Service, should_retry: bool) -> bool:
    """Whether there is a speech model to listen with, trying again on a later start; says so when there is none.

    Args:
        service: The service about to listen.
        should_retry: Whether the model was already missing before this start.
    """
    if should_retry and isinstance(service.backend, Unheard):
        service.backend = load(service)
    if not isinstance(service.backend, Unheard):
        return True

    message = lang.warning_words(lang.told_in(service.lang), UNAVAILABLE_KEY)
    service._emit("error", {"message": message})

    return False
