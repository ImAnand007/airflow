from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from . import lang, speechmodel

if TYPE_CHECKING:
    from .service import Service


def request_language(service: Service, language: str) -> None:
    """Queue a language for the next listener generation."""
    with service._lock:
        service._requested_language = language


def apply_language(service: Service) -> None:
    """Rebuild language-dependent speech components between listeners."""
    while not service.is_set():
        with service._lock:
            language = service._requested_language
        if language == service.lang or _apply_once(service, language):
            return


def _apply_once(service: Service, language: str) -> bool:
    from transcription import second

    backend = speechmodel.load(service, language)
    hearing = second.from_config(service.live.router.understood, language=language)
    default_language = lang.available()[0] if language == "auto" else language
    with service._lock:
        if service._requested_language != language:
            return False
        service.lang = language
        service.backend = backend
        service.second = hearing
        service.default_lang = default_language
        if service.capture is not None:
            service.capture.settings = replace(service.capture.settings, language=default_language)
        return True
