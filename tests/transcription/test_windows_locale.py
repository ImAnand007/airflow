from __future__ import annotations

import ctypes

from runtime.host import locale as host_locale
from runtime.host.windows import locale
from transcription import langid


def _reader(tags: list[str]) -> locale.ReadLanguages:
    text = "".join(f"{tag}\x00" for tag in tags) + "\x00"

    def read(flags: int, buffer: ctypes.Array | None, size: ctypes.c_uint32) -> int:
        size.value = len(text)
        if buffer is None:
            return 1

        buffer.value = text
        return 1

    return read


def test_the_language_list_is_split_on_its_double_null_terminator() -> None:
    assert locale.user_preferred_languages(_reader(["es-AR", "en-US"])) == ["es-AR", "en-US"]


def test_an_empty_language_list_reads_as_no_languages() -> None:
    assert locale.user_preferred_languages(_reader([])) == []


def test_a_failed_first_call_reads_as_no_languages() -> None:
    assert locale.user_preferred_languages(lambda flags, buffer, size: 0) == []


def test_a_failed_second_call_reads_as_no_languages() -> None:
    def read(flags: int, buffer: ctypes.Array | None, size: ctypes.c_uint32) -> int:
        if buffer is None:
            size.value = 6
            return 1

        return 0

    assert locale.user_preferred_languages(read) == []


def test_a_missing_native_call_reads_as_no_languages() -> None:
    def read(flags: int, buffer: ctypes.Array | None, size: ctypes.c_uint32) -> int:
        raise OSError("GetUserPreferredUILanguages is unavailable")

    assert locale.user_preferred_languages(read) == []


def test_the_call_asks_for_language_names() -> None:
    seen: list[int] = []

    def read(flags: int, buffer: ctypes.Array | None, size: ctypes.c_uint32) -> int:
        seen.append(flags)
        if buffer is None:
            size.value = 4
            return 1

        buffer.value = "en\x00\x00"
        return 1

    locale.user_preferred_languages(read)

    assert seen == [locale.MUI_LANGUAGE_NAME, locale.MUI_LANGUAGE_NAME]


def test_the_language_buffer_is_a_wide_character_buffer() -> None:
    def read(flags: int, buffer: ctypes.Array | None, size: ctypes.c_uint32) -> int:
        if buffer is None:
            size.value = 4
            return 1

        assert isinstance(buffer, ctypes.Array)
        assert buffer._type_ is ctypes.c_wchar
        buffer.value = "en\x00\x00"
        return 1

    assert locale.user_preferred_languages(read) == ["en"]


def test_the_windows_platform_reads_the_windows_languages() -> None:
    assert host_locale.system_language_tags("win32", lambda: ["es-AR", "en-US"]) == ["es-AR", "en-US"]


def test_a_platform_without_a_language_source_reads_no_languages() -> None:
    assert host_locale.system_language_tags("linux") == []


def test_the_macos_source_reads_the_ns_locale_languages() -> None:
    assert host_locale.macos_language_tags(lambda: ["es-AR", "en-US"]) == ["es-AR", "en-US"]


def test_the_macos_source_fails_closed_when_the_framework_is_unavailable() -> None:
    def read() -> list[str]:
        raise OSError("Foundation is unavailable")

    assert host_locale.macos_language_tags(read) == []


def test_preferred_takes_the_first_system_language_that_has_a_pack() -> None:
    assert langid.preferred(["en", "es"], lambda: ["fr-FR", "es-AR", "en-US"]) == "es"


def test_preferred_matches_a_system_tag_by_its_base_code() -> None:
    assert langid.preferred(["en", "es"], lambda: ["ES-ar"]) == "es"


def test_preferred_falls_back_to_the_first_candidate_when_no_system_language_matches() -> None:
    assert langid.preferred(["en", "es"], lambda: ["de-DE"]) == "en"


def test_preferred_reads_no_system_languages_as_the_first_candidate() -> None:
    assert langid.preferred(["en", "es"], lambda: []) == "en"
