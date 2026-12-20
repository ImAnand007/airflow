from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pytest

from runtime import ocrprivacy, privacy, vision
from runtime.axtree import Element, Snapshot
from runtime.binding import Binding
from runtime.fast import config
from runtime.picturebudget import capture_context
from runtime.picturescreen import Captured, PictureScreen
from tests.support.vision_pixels import Pixels as SupportPixels

APP = {"pid": 4, "bundle_id": "org.example.board"}
BOX = [0.1, 0.1, 0.2, 0.1]


@pytest.fixture(autouse=True)
def strict_looking(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pin the shipped privacy gates on: what this file checks is what they refuse."""
    monkeypatch.setitem(config(), "look", {"enabled": True, "always": True, "strict": True})


class Accessibility:
    def app_element(self, pid: int) -> int:
        return pid

    def attr_raw(self, handle: object, name: str) -> object:
        assert name == "AXFocusedWindow"
        return "board"

    def attr(self, handle: object, name: str) -> int:
        assert name == "AXWindowNumber"
        return 7


class Reader:
    ax = Accessibility()

    def actual_front(self) -> dict[str, object]:
        return dict(APP)


class Pixels(SupportPixels):
    def __init__(self, accurate: object, fast: object) -> None:
        super().__init__()
        self.accurate = accurate
        self.fast = fast
        self.levels: list[str] = []

    def read_text(self, image: object, languages: Sequence[str] | None = None, min_confidence: float = 0.4,
                  max_words_per_line: int = 8, level: str = "ui") -> object:
        assert image is self.image
        self.levels.append(level)
        return self.accurate if level == "accurate" else self.fast


def _cloud(accurate: object, fast: object) -> tuple[PictureScreen, Pixels, Captured]:
    pixels = Pixels(accurate, fast)
    screen = PictureScreen(Reader(), lambda: True, lambda: pixels)
    context = capture_context(Snapshot(app=APP, window="Board", binding=Binding("board")))
    assert context is not None

    captured = screen.capture(context)
    assert captured is not None

    return screen, pixels, captured


@pytest.mark.parametrize(
    "labels",
    [
        [("Enter your pass word hint", BOX)], [("Contra seña", BOX)],
        [("Enter your pass - word hint", BOX)], [("C V V", BOX)],
        [("Enter your pass\nword hint", BOX)], [("Enter your pass", BOX), ("word\nhint", BOX)],
        [("Complete all nine fields and then enter your pass word hint now", BOX)],
        [("one two three four five six seven eight nine contra seña", BOX)],
        [("security-code", BOX)], [("securitycode", BOX)], [("secu rity code", BOX)],
        [("security_code", BOX)], [("security.code", BOX)], [("secu-rity_code", BOX)],
    ],
)
def test_split_sensitive_phrases_within_one_reading_are_rejected(
    labels: list[tuple[str, list[float]]],
) -> None:
    assert ocrprivacy.has_sensitive_labels(labels)


@pytest.mark.parametrize(
    "labels",
    [
        [("Draw", BOX)], [("Save", BOX)], [("PasswordManager", BOX)], [("my_password_field", BOX)],
        [("passwordless login", BOX)], [("shipping", BOX)], [("shipping label", BOX)],
        [("pass this word", BOX)], [("C", BOX), ("V", BOX)],
    ],
)
def test_benign_controls_and_identifier_substrings_stay_allowed(
    labels: list[tuple[str, list[float]]],
) -> None:
    assert not ocrprivacy.has_sensitive_labels(labels)


@pytest.mark.parametrize(
    "term",
    ["password", "security code", "private browsing", "contraseña", "código de seguridad",
     "navegación privada"],
)
def test_sensitive_terms_from_both_languages_are_rejected(term: str) -> None:
    assert privacy.is_sensitive_text(term)
    assert ocrprivacy.has_sensitive_labels([(term, BOX)])


def test_sensitive_pattern_cache_can_be_cleared_before_reloading() -> None:
    privacy._sensitive_pattern.cache_clear()

    assert privacy.is_sensitive_text("Código de seguridad")
    assert privacy.is_sensitive_text("password")
    assert not privacy.is_sensitive_text("shipping")


def test_picture_phrases_loads_a_validated_alternate_root(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    (data / "picture.yaml").write_text("en:\n  - hammer\nes:\n  - martillo\n", encoding="utf-8")

    assert privacy.picture_phrases(tmp_path) == ("hammer", "martillo")


def test_picture_phrases_requires_both_supported_languages(tmp_path: Path) -> None:
    data = tmp_path / "data"
    data.mkdir()
    (data / "picture.yaml").write_text("en:\n  - hammer\n", encoding="utf-8")

    with pytest.raises(ValueError, match="Missing picture vocabulary"):
        privacy.picture_phrases(tmp_path)


def _snapshot() -> Snapshot:
    app = {"pid": 7, "bundle_id": "com.example.editor", "name": "Editor"}
    return Snapshot(app=app, elements=[Element(1, "AXButton", "button", "Save")])


def _augment(snapshot: Snapshot, found: list[tuple[str, list[float]]]) -> int:
    return vision.augment(
        snapshot,
        grab=lambda pid: (object(), [100.0, 200.0, 1000.0, 800.0]),
        read=lambda image, *args: found,
        allowed=lambda: True,
    )


@pytest.mark.parametrize(
    "label",
    ["Enter your pass word hint", "Contra seña", "Enter your pass - word hint", "C V V"],
)
def test_vision_augment_rejects_split_sensitive_text_on_one_line(label: str) -> None:
    snapshot = _snapshot()

    added = _augment(snapshot, [("Draw", BOX), (label, BOX)])

    assert added == 0
    assert not any(element.seen for element in snapshot.elements)
    assert label not in snapshot.serialize(private=False)


def test_vision_augment_attaches_a_benign_long_line() -> None:
    snapshot = _snapshot()
    label = "one two three four five six seven eight nine ten"

    added = _augment(snapshot, [(label, BOX)])

    assert added == 1


@pytest.mark.parametrize(
    "accurate",
    [[("Enter your pass word hint", BOX)], [("Contra seña", BOX)], [("C V V", BOX)]],
)
def test_cloud_ocr_blocks_split_sensitive_text_before_fast(accurate: list[tuple[str, list[float]]]) -> None:
    screen, pixels, captured = _cloud(accurate, [("Draw", BOX)])

    assert not screen.is_safe_text(captured)
    assert pixels.levels == ["accurate"]


def test_cloud_ocr_blocks_split_sensitive_text_in_fast() -> None:
    screen, pixels, captured = _cloud([("Draw", BOX)], [("Enter your pass - word hint", BOX)])

    assert not screen.is_safe_text(captured)
    assert pixels.levels == ["accurate", "fast"]
