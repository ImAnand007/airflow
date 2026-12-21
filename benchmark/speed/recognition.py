from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from PIL import Image, ImageChops, ImageDraw

from runtime.host.levels import Label, UI_LEVEL
from runtime.incremental import IncrementalOcr, Identity, RecognitionSettings

BASE_WIDTH = 320
BASE_HEIGHT = 200
SCALES = (1, 2)
IDENTICAL = "identical"
LOCALIZED = "localized"
REMOTE = "remote"
SCROLL = "scroll"
SEAM = "seam"
VARIANTS = (IDENTICAL, LOCALIZED, REMOTE, SCROLL, SEAM)
BACKGROUND = (238, 240, 244)
MARKER_WIDTH = 48
MARKER_HEIGHT = 16
SCROLL_OFFSET = 8
SCROLLED_TEXTS = ("Open", "Edit", "Paste")
REMOTE_REPLACEMENTS = (("Save", "New"), ("Undo", "Cancel"), ("Paste", "Retry"))
LOCALIZED_REPLACEMENTS = (("Edit", "Rename"),)

PALETTE = (
    ("Save", (204, 48, 48)),
    ("Open", (48, 150, 72)),
    ("Close", (50, 90, 210)),
    ("Send", (230, 140, 24)),
    ("Edit", (140, 60, 190)),
    ("Undo", (24, 160, 180)),
    ("Copy", (110, 110, 40)),
    ("Paste", (190, 80, 120)),
    ("Find", (60, 60, 60)),
    ("Rename", (230, 200, 40)),
    ("New", (200, 120, 60)),
    ("Cancel", (80, 170, 140)),
    ("Retry", (160, 100, 200)),
    ("Redo", (30, 110, 150)),
)
COLORS = dict(PALETTE)
SETTINGS = RecognitionSettings(
    languages=("en-US",),
    min_confidence=0.4,
    max_words_per_line=1,
    level=UI_LEVEL,
)
Box = tuple[float, float, float, float]
NormalizedLabel = tuple[str, Box]


@dataclass(frozen=True)
class Marker:
    text: str
    left: int
    top: int


BASE_MARKERS = (
    Marker("Save", 20, 20),
    Marker("Open", 136, 20),
    Marker("Close", 252, 20),
    Marker("Send", 20, 80),
    Marker("Edit", 136, 80),
    Marker("Undo", 252, 80),
    Marker("Copy", 20, 160),
    Marker("Paste", 136, 160),
    Marker("Find", 252, 160),
)
SEAM_MARKERS = BASE_MARKERS + (Marker("Redo", 190, 80),)


@dataclass(frozen=True)
class ModeCounts:
    ocr_calls: int
    full_reads: int
    crop_reads: int
    crop_attempts: int
    input_pixels: int
    labels: tuple[NormalizedLabel, ...]


@dataclass(frozen=True)
class RecognitionCase:
    variant: str
    scale: int
    width: int
    height: int
    full: ModeCounts
    incremental: ModeCounts


@dataclass(frozen=True)
class RecognitionSummary:
    cases: list[RecognitionCase]


def draw_window(markers: Sequence[Marker], scale: int) -> Image.Image:
    """Draw a synthetic window with filled marker rectangles at one scale."""
    size = (BASE_WIDTH * scale, BASE_HEIGHT * scale)
    picture = Image.new("RGB", size, BACKGROUND)
    draw = ImageDraw.Draw(picture)
    for marker in markers:
        left = marker.left * scale
        top = marker.top * scale
        right = left + MARKER_WIDTH * scale - 1
        bottom = top + MARKER_HEIGHT * scale - 1
        draw.rectangle([left, top, right, bottom], fill=COLORS[marker.text])

    return picture


def _replaced(markers: Sequence[Marker], replacements: Sequence[tuple[str, str]]) -> tuple[Marker, ...]:
    lookup = dict(replacements)

    return tuple(Marker(lookup.get(marker.text, marker.text), marker.left, marker.top) for marker in markers)


def _shifted(markers: Sequence[Marker], texts: Sequence[str], offset_in_pixels: int) -> tuple[Marker, ...]:
    return tuple(
        Marker(marker.text, marker.left, marker.top + offset_in_pixels) if marker.text in texts else marker
        for marker in markers
    )


def build_frames(variant: str, scale: int) -> list[Image.Image]:
    """Return the initial frame and the following frames for one scenario."""
    base = draw_window(BASE_MARKERS, scale)
    if variant == IDENTICAL:
        return [base, base.copy(), base.copy()]

    if variant == LOCALIZED:
        changed = draw_window(_replaced(BASE_MARKERS, LOCALIZED_REPLACEMENTS), scale)
        return [base, changed]

    if variant == REMOTE:
        changed = draw_window(_replaced(BASE_MARKERS, REMOTE_REPLACEMENTS), scale)
        return [base, changed]

    if variant == SCROLL:
        changed = draw_window(_shifted(BASE_MARKERS, SCROLLED_TEXTS, SCROLL_OFFSET), scale)
        return [base, changed]

    if variant == SEAM:
        changed = draw_window(_replaced(SEAM_MARKERS, LOCALIZED_REPLACEMENTS), scale)
        return [draw_window(SEAM_MARKERS, scale), changed]

    raise ValueError(f"unknown recognition variant: {variant!r}")


def _color_bbox(picture: Image.Image, color: tuple[int, int, int]) -> tuple[int, int, int, int] | None:
    difference = ImageChops.difference(picture, Image.new("RGB", picture.size, color))
    red, green, blue = difference.split()
    combined = ImageChops.lighter(ImageChops.lighter(red, green), blue)
    mask = combined.point(lambda value: 255 if value == 0 else 0)

    return mask.getbbox()


def read_marker_labels(picture: Image.Image) -> list[Label]:
    """Read synthetic marker rectangles as normalized labels."""
    width, height = picture.size
    labels: list[Label] = []
    for text, color in PALETTE:
        bbox = _color_bbox(picture, color)
        if bbox is None:
            continue

        left, top, right, bottom = bbox
        labels.append((text, [left / width, top / height, (right - left) / width, (bottom - top) / height]))

    return labels


class MarkerReader:
    def __init__(self) -> None:
        self.call_sizes: list[tuple[int, int]] = []
        self.input_pixels = 0

    def __call__(self, image: object, languages: Sequence[str] | None = None, min_confidence: float = 0.4,
                 max_words_per_line: int = 8, level: str = UI_LEVEL) -> list[Label]:
        """Read a synthetic image and count the call and its input pixels."""
        if not isinstance(image, Image.Image):
            raise TypeError("MarkerReader expects a Pillow image")

        self.call_sizes.append(image.size)
        self.input_pixels += image.width * image.height

        return read_marker_labels(image)

    def counts(self, identity: Identity, labels: Sequence[Label], crop_attempts: int = 0) -> ModeCounts:
        """Return the measured OCR work of the calls this reader handled."""
        call_sizes = self.call_sizes
        full_reads = sum(1 for size in call_sizes if size == identity.image_size)

        return ModeCounts(len(call_sizes), full_reads, len(call_sizes) - full_reads, crop_attempts,
                          self.input_pixels, _normalized_labels(labels))


class FramePixels:
    def __init__(self, frames: Sequence[Image.Image]) -> None:
        self.frames = list(frames)
        self.index = 0

    def __call__(self, image: object) -> Image.Image | None:
        """Return the next synthetic frame for an incremental read."""
        picture = self.frames[self.index]
        self.index += 1

        return picture


class PillowCrop:
    def __init__(self) -> None:
        self.boxes: list[tuple[int, int, int, int]] = []

    def __call__(self, picture: Image.Image, box: tuple[int, int, int, int]) -> Image.Image | None:
        """Crop a synthetic frame and record the requested pixel box."""
        self.boxes.append(box)

        return picture.crop(box)


def _normalized_labels(labels: Sequence[Label]) -> tuple[NormalizedLabel, ...]:
    entries = ((text, (box[0], box[1], box[2], box[3])) for text, box in labels)

    return tuple(sorted(entries, key=lambda entry: (entry[0], entry[1])))


def run_full(frames: Sequence[Image.Image], identity: Identity) -> ModeCounts:
    """Read every frame in full and return the measured OCR work."""
    reader = MarkerReader()
    labels: list[Label] = []
    settings = identity.settings
    for frame in frames:
        labels = reader(frame, settings.languages, settings.min_confidence, settings.max_words_per_line,
                        settings.level)

    return reader.counts(identity, labels)


def run_incremental(frames: Sequence[Image.Image], identity: Identity) -> ModeCounts:
    """Feed every frame through the incremental reader and return the measured OCR work."""
    reader = MarkerReader()
    crop = PillowCrop()
    engine = IncrementalOcr(FramePixels(frames), crop, reader)
    labels: list[Label] = []
    for _ in frames:
        labels = engine.read(identity, object())

    return reader.counts(identity, labels, len(crop.boxes))


def recognition_identity(scale: int) -> Identity:
    """Build the window identity for one synthetic scale."""
    return Identity(
        pid=101,
        bundle="com.example.bench",
        window="Recognition",
        document="doc-1",
        frame=(0.0, 0.0, float(BASE_WIDTH), float(BASE_HEIGHT)),
        image_size=(BASE_WIDTH * scale, BASE_HEIGHT * scale),
        settings=SETTINGS,
    )


def _measure_case(variant: str, scale: int) -> RecognitionCase:
    identity = recognition_identity(scale)
    frames = build_frames(variant, scale)
    width, height = identity.image_size

    return RecognitionCase(
        variant=variant,
        scale=scale,
        width=width,
        height=height,
        full=run_full(frames, identity),
        incremental=run_incremental(frames, identity),
    )


def run_benchmark() -> RecognitionSummary:
    """Run every recognition scenario at every scale and return measured counts."""
    cases = [_measure_case(variant, scale) for variant in VARIANTS for scale in SCALES]

    return RecognitionSummary(cases=cases)
