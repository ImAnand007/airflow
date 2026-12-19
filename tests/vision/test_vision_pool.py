from __future__ import annotations

from dataclasses import dataclass

import pytest

from runtime.host import recognition


@dataclass(frozen=True)
class FakePoint:
    x: float
    y: float


@dataclass(frozen=True)
class FakeSize:
    width: float
    height: float


@dataclass(frozen=True)
class FakeRect:
    x: float
    y: float
    width: float
    height: float

    @property
    def origin(self) -> FakePoint:
        return FakePoint(self.x, self.y)

    @property
    def size(self) -> FakeSize:
        return FakeSize(self.width, self.height)


class FakePoolState:
    def __init__(self) -> None:
        self.is_active = False

    def require_active(self) -> None:
        if not self.is_active:
            raise AssertionError("native Vision call outside the autorelease pool")


class FakePool:
    def __init__(self, state: FakePoolState) -> None:
        self._state = state
        self.entered = 0
        self.exited = 0
        self.exception: BaseException | None = None

    def __enter__(self) -> FakePool:
        self.entered += 1
        self._state.is_active = True
        return self

    def __exit__(self, exception_type: object, exception: BaseException | None,
                 traceback: object) -> bool:
        self.exited += 1
        self._state.is_active = False
        self.exception = exception
        return False


class FakeObjc:
    def __init__(self) -> None:
        self.state = FakePoolState()
        self.pools: list[FakePool] = []

    def autorelease_pool(self) -> FakePool:
        pool = FakePool(self.state)
        self.pools.append(pool)
        return pool


class FakeNativeString:
    def __init__(self, text: str) -> None:
        self._text = text

    def __str__(self) -> str:
        return self._text


class FakeRangeResult:
    def __init__(self, vision: FakeVision, box: FakeRect) -> None:
        self._vision = vision
        self._box = box

    def boundingBox(self) -> FakeRect:
        self._vision.require_active()
        return self._box


class FakeCandidate:
    def __init__(self, vision: FakeVision, text: str, confidence: float,
                 word_boxes: dict[tuple[int, int], FakeRect]) -> None:
        self._vision = vision
        self._text = text
        self._confidence = confidence
        self._word_boxes = word_boxes

    def string(self) -> FakeNativeString:
        self._vision.require_active()
        return FakeNativeString(self._text)

    def confidence(self) -> float:
        self._vision.require_active()
        return self._confidence

    def boundingBoxForRange_error_(self, range_: tuple[int, int],
                                   error: object) -> tuple[FakeRangeResult | None, object]:
        self._vision.require_active()
        box = self._word_boxes.get(range_)
        return (FakeRangeResult(self._vision, box) if box is not None else None), error


class FakeObservation:
    def __init__(self, vision: FakeVision, text: str, confidence: float, box: FakeRect,
                 word_boxes: dict[tuple[int, int], FakeRect] | None = None) -> None:
        self._vision = vision
        self._box = box
        self._candidates = [FakeCandidate(vision, text, confidence, word_boxes or {})]

    def topCandidates_(self, maximum: int) -> list[FakeCandidate]:
        self._vision.require_active()
        return self._candidates

    def boundingBox(self) -> FakeRect:
        self._vision.require_active()
        return self._box


class FakeRequest:
    def __init__(self, vision: FakeVision) -> None:
        self._vision = vision
        self.level: object = None
        self.uses_language_correction: object = None
        self.languages: list[str] | None = None
        self.results_calls = 0

    def setRecognitionLevel_(self, level: object) -> None:
        self._vision.require_active()
        self.level = level

    def setUsesLanguageCorrection_(self, uses_language_correction: object) -> None:
        self._vision.require_active()
        self.uses_language_correction = uses_language_correction

    def setRecognitionLanguages_(self, languages: list[str]) -> None:
        self._vision.require_active()
        self.languages = languages

    def results(self) -> list[FakeObservation]:
        self._vision.require_active()
        self.results_calls += 1
        return self._vision.observations


class FakeRequestAllocator:
    def __init__(self, vision: FakeVision) -> None:
        self._vision = vision

    def init(self) -> FakeRequest:
        self._vision.require_active()
        request = FakeRequest(self._vision)
        self._vision.requests.append(request)
        return request


class FakeRequestFactory:
    def __init__(self, vision: FakeVision) -> None:
        self._vision = vision

    def alloc(self) -> FakeRequestAllocator:
        self._vision.require_active()
        return FakeRequestAllocator(self._vision)


class FakeHandler:
    def __init__(self, vision: FakeVision) -> None:
        self._vision = vision
        self.requests: list[object] = []

    def performRequests_error_(self, requests: list[object], error: object) -> tuple[bool, object]:
        self._vision.require_active()
        self.requests.extend(requests)
        if self._vision.failure is not None:
            raise self._vision.failure
        return self._vision.ok, error


class FakeHandlerAllocator:
    def __init__(self, vision: FakeVision) -> None:
        self._vision = vision

    def initWithCGImage_options_(self, image: object, options: object) -> FakeHandler:
        self._vision.require_active()
        handler = FakeHandler(self._vision)
        self._vision.handlers.append(handler)
        return handler


class FakeHandlerFactory:
    def __init__(self, vision: FakeVision) -> None:
        self._vision = vision

    def alloc(self) -> FakeHandlerAllocator:
        self._vision.require_active()
        return FakeHandlerAllocator(self._vision)


class FakeVision:
    VNRequestTextRecognitionLevelFast = "fast"
    VNRequestTextRecognitionLevelAccurate = "accurate"

    def __init__(self, state: FakePoolState, observations: list[FakeObservation] | None = None,
                 ok: bool = True, failure: Exception | None = None) -> None:
        self._state = state
        self.observations = observations or []
        self.ok = ok
        self.failure = failure
        self.requests: list[FakeRequest] = []
        self.handlers: list[FakeHandler] = []
        self.VNRecognizeTextRequest = FakeRequestFactory(self)
        self.VNImageRequestHandler = FakeHandlerFactory(self)

    def require_active(self) -> None:
        self._state.require_active()


class VisionFailure(Exception):
    pass


def options(level: str = recognition.FAST_LEVEL) -> recognition._RecognitionOptions:
    return recognition._RecognitionOptions(image=object(), languages=["es"], min_confidence=0.4,
                                          max_words_per_line=8, level=level)


def test_a_vision_pass_runs_native_calls_inside_the_pool_and_returns_only_python_values() -> None:
    objc = FakeObjc()
    line_box = FakeRect(0.0, 0.25, 0.5, 0.125)
    word_box = FakeRect(0.0, 0.25, 0.2, 0.125)
    vision = FakeVision(objc.state)
    vision.observations = [FakeObservation(vision, "Open File", 0.9, line_box,
                                           {(0, 4): word_box, (5, 4): word_box})]

    labels = recognition._recognize_inside_pool(objc, vision, options())

    assert labels == [("Open File", [0.0, 0.625, 0.5, 0.125]),
                      ("Open", [0.0, 0.625, 0.2, 0.125]),
                      ("File", [0.0, 0.625, 0.2, 0.125])]
    assert all(type(text) is str for text, _ in labels)
    assert all(type(box) is list and all(type(value) is float for value in box) for _, box in labels)
    assert len(objc.pools) == 1
    assert (objc.pools[0].entered, objc.pools[0].exited) == (1, 1)
    assert objc.state.is_active is False
    assert vision.requests[0].level == "fast"
    assert vision.requests[0].uses_language_correction is False
    assert vision.requests[0].languages == ["es"]


def test_a_native_vision_failure_exits_the_pool_and_propagates_the_same_error() -> None:
    objc = FakeObjc()
    failure = VisionFailure("recognition failed")
    vision = FakeVision(objc.state, failure=failure)

    with pytest.raises(VisionFailure) as caught:
        recognition._recognize_inside_pool(objc, vision, options())

    assert caught.value is failure
    assert len(objc.pools) == 1
    assert (objc.pools[0].entered, objc.pools[0].exited) == (1, 1)
    assert objc.pools[0].exception is failure
    assert objc.state.is_active is False


def test_an_unsuccessful_vision_request_returns_no_labels_after_the_pool_exits() -> None:
    objc = FakeObjc()
    vision = FakeVision(objc.state, ok=False)
    vision.observations = [FakeObservation(vision, "Open File", 0.9, FakeRect(0.0, 0.25, 0.5, 0.125))]

    labels = recognition._recognize_inside_pool(objc, vision, options(recognition.ACCURATE_LEVEL))

    assert labels == []
    assert vision.requests[0].results_calls == 0
    assert (objc.pools[0].entered, objc.pools[0].exited) == (1, 1)
    assert objc.state.is_active is False
    assert vision.requests[0].level == "accurate"
