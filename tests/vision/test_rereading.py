from __future__ import annotations

import inspect
import sys
import types
from collections.abc import Sequence

import pytest
from PIL import Image

from runtime import pointchange, pointrules, pointwords, seencheck, vision
from runtime.actions import parse_line
from runtime.axtree import Element
from runtime.host import ocrbridge
from runtime.host.levels import Label
from runtime.pointrules import Judged
from runtime.rereading import RereadWords
from tests.support.point_fakes import Reader, board

LANGUAGES = ["es", "en"]


class PillowGraphics:
    def to_picture(self, image: object) -> Image.Image | None:
        """The picture itself, or None for what is not one."""
        return image if isinstance(image, Image.Image) else None

    def size(self, image: object) -> tuple[int, int] | None:
        """The size of a picture."""
        return image.size if isinstance(image, Image.Image) else None

    def crop(self, image: object, box: tuple[int, int, int, int]) -> object | None:
        """No part is asked for."""
        return None


class CountingRecognizer:
    def __init__(self) -> None:
        self.calls = 0

    def __call__(self, image: object, languages: Sequence[str] | None = None, min_confidence: float = 0.4,
                 max_words_per_line: int = 8, level: str = "ui") -> list[Label]:
        """Name each pass by its number, so a new pass is told from an old one."""
        self.calls += 1

        return [(f"pass {self.calls}", [0.1, 0.1, 0.5, 0.5])]


def place(color: str = "white") -> Image.Image:
    return Image.new("RGB", (48, 16), color)


def test_a_new_capture_with_the_same_pixels_is_not_recognized_again() -> None:
    recognizer = CountingRecognizer()
    read = RereadWords(recognizer, PillowGraphics())

    first, second = read(place(), LANGUAGES), read(place(), LANGUAGES)

    assert first == second == [("pass 1", [0.1, 0.1, 0.5, 0.5])]
    assert recognizer.calls == 1


def test_one_changed_pixel_is_recognized_again() -> None:
    recognizer = CountingRecognizer()
    read = RereadWords(recognizer, PillowGraphics())
    changed = place()
    changed.putpixel((47, 15), (255, 255, 254))

    read(place(), LANGUAGES)

    assert read(changed, LANGUAGES)[0][0] == "pass 2"


@pytest.mark.parametrize("asked", [{"languages": ["en"]}, {"languages": LANGUAGES, "level": "fast"}])
def test_the_same_pixels_asked_another_way_are_recognized_again(asked: dict) -> None:
    recognizer = CountingRecognizer()
    read = RereadWords(recognizer, PillowGraphics())

    read(place(), LANGUAGES)
    read(place(), **asked)

    assert recognizer.calls == 2


def test_an_image_whose_pixels_cannot_be_compared_is_always_recognized() -> None:
    recognizer = CountingRecognizer()
    read = RereadWords(recognizer, PillowGraphics())

    read(object(), LANGUAGES)
    read(object(), LANGUAGES)

    assert recognizer.calls == 2


def test_a_failed_recognition_is_tried_again() -> None:
    class FailingOnce(CountingRecognizer):
        def __call__(self, *arguments: object, **options: object) -> list[Label]:
            """Fail the first pass only."""
            if not self.calls:
                self.calls += 1
                raise RuntimeError("the recognizer failed")

            return super().__call__(*arguments, **options)

    read = RereadWords(FailingOnce(), PillowGraphics())
    with pytest.raises(RuntimeError):
        read(place(), LANGUAGES)

    assert read(place(), LANGUAGES)[0][0] == "pass 2"


class EmptyOnce(CountingRecognizer):
    def __call__(self, *arguments: object, **options: object) -> list[Label]:
        """Find nothing in the first pass only."""
        labels = super().__call__(*arguments, **options)

        return labels if self.calls > 1 else []


def test_a_pass_that_gave_no_labels_is_never_kept() -> None:
    read = RereadWords(EmptyOnce(), PillowGraphics())

    assert [read(place(), LANGUAGES) for _ in range(3)] == [[], *[[("pass 2", [0.1, 0.1, 0.5, 0.5])]] * 2]


class ScriptedVision(types.ModuleType):
    """The native recognizer: each pass gives the next text at the middle, None when it reports not ok."""

    VNRequestTextRecognitionLevelAccurate = 0
    VNRequestTextRecognitionLevelFast = 1

    def __init__(self, *texts: str | None) -> None:
        super().__init__("Vision")
        self.VNImageRequestHandler = self.VNRecognizeTextRequest = self
        self.texts = texts
        self.passes = 0

    def alloc(self) -> ScriptedVision:
        """Stand for the native objects of one pass."""
        return self

    init = alloc

    def setRecognitionLevel_(self, level: int) -> None:
        """Take any level."""

    def setUsesLanguageCorrection_(self, is_used: bool) -> None:
        """Take any correction."""

    def setRecognitionLanguages_(self, languages: list[str]) -> None:
        """Take any languages."""

    def initWithCGImage_options_(self, image: object, options: dict) -> ScriptedVision:
        """Take any image."""
        return self

    def performRequests_error_(self, requests: list[object], error: object) -> tuple[bool, None]:
        """Count one pass over the pixels."""
        self.passes += 1

        return self.texts[self.passes - 1] is not None, None

    def results(self) -> list[ScriptedVision]:
        """Find one text."""
        return [self]

    def topCandidates_(self, most: int) -> list[ScriptedVision]:
        """Read it in one way."""
        return [self]

    def string(self) -> str | None:
        """The text of this pass."""
        return self.texts[self.passes - 1]

    def confidence(self) -> float:
        """Be sure of it."""
        return 1.0

    def boundingBox(self) -> types.SimpleNamespace:
        """Place it at the middle."""
        return types.SimpleNamespace(origin=types.SimpleNamespace(x=0.4, y=0.4),
                                     size=types.SimpleNamespace(width=0.2, height=0.2))


def scripted(monkeypatch: pytest.MonkeyPatch, *texts: str | None) -> ScriptedVision:
    pytest.importorskip("objc")
    recognizer = ScriptedVision(*texts)
    monkeypatch.setitem(sys.modules, "Vision", recognizer)

    return recognizer


def test_pixels_vision_failed_on_are_recognized_again(monkeypatch: pytest.MonkeyPatch) -> None:
    recognizer = scripted(monkeypatch, None, "Delete")
    read = RereadWords(vision.read_text, PillowGraphics())

    found = [[text for text, _ in read(place(), LANGUAGES)] for _ in range(3)]

    assert found == [[], ["Delete"], ["Delete"]]
    assert recognizer.passes == 2


def drawn_window(shade: float) -> object:
    quartz = pytest.importorskip("Quartz")
    context = quartz.CGBitmapContextCreate(None, 800, 600, 8, 3200, quartz.CGColorSpaceCreateDeviceRGB(),
                                           quartz.kCGImageAlphaNoneSkipLast)
    quartz.CGContextSetGrayFillColor(context, shade, 1.0)
    quartz.CGContextFillRect(context, quartz.CGRectMake(0, 0, 800, 600))

    return quartz.CGBitmapContextCreateImage(context)


def click_reader(*shades: float) -> pointrules.ReadPoint:
    """What a click asks at its point, over a new capture of an 800 by 600 window for each check."""
    windows = iter([drawn_window(shade) for shade in shades])
    read = RereadWords(vision.read_text, ocrbridge.default_graphics())

    return lambda reader, pid, x, y: pointwords.under(
        reader, pid, x, y, grab=lambda _: (next(windows), [0.0, 0.0, 800.0, 600.0]), read=read,
        allowed=lambda: True, name=lambda *_: "")


def judged(read: pointrules.ReadPoint) -> Judged:
    snapshot = board()

    return pointrules.judge(parse_line("press #1 200 200"), snapshot, snapshot.get(1), Reader(), read=read)


def test_a_click_reads_its_point_through_the_reader_that_keeps_the_last_labels() -> None:
    assert isinstance(inspect.signature(pointwords.under).parameters["read"].default, RereadWords)


@pytest.mark.parametrize(("shades", "passes"), [((0.2, 0.2, 0.2), 1), ((0.4, 0.8, 0.4), 3)])
def test_the_checks_of_one_click_recognize_its_point_once_while_nothing_is_drawn_there(
        monkeypatch: pytest.MonkeyPatch, shades: tuple[float, ...], passes: int) -> None:
    recognizer = scripted(monkeypatch, "Next", "Next", "Next")
    read = click_reader(*shades)

    assert [read(None, 7, 200.0, 100.0).words for _ in shades] == ["Next"] * 3
    assert recognizer.passes == passes


@pytest.mark.parametrize("word", ["Paste", "Delete"])
def test_a_word_vision_failed_to_read_at_first_still_refuses_the_click_before_dispatch(
        monkeypatch: pytest.MonkeyPatch, word: str) -> None:
    scripted(monkeypatch, None, word)
    read = click_reader(0.5, 0.5)

    before, at_dispatch = judged(read), judged(read)

    assert pointchange.change_reason(before, at_dispatch)


def test_a_target_vision_failed_to_read_at_first_is_not_kept_stale(monkeypatch: pytest.MonkeyPatch) -> None:
    scripted(monkeypatch, None, "Save")
    read = click_reader(0.6, 0.6)
    target = Element(1, "AXStaticText", "link", "Save", frame=[180.0, 90.0, 40.0, 20.0], seen=True)

    checks = [seencheck.verify_target(object(), 7, target, read) for _ in range(2)]

    assert checks == [seencheck.STALE_SEEN, None]
