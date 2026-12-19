from __future__ import annotations

import argparse
import json
import re
import time
from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace
from typing import Protocol

from PIL import Image, ImageDraw, ImageFont

from benchmark import paired, retina
from benchmark.retina import SyntheticWindow
from runtime.host.recognition import read_text
from runtime.lang import fold

LANGUAGES = ("es-ES", "en-US")
MIN_CONFIDENCE = 0.4
MAX_WORDS_PER_LINE = 8
MODES = ("accurate", "fast")
FONT_SIZES_IN_POINTS = (12, 13, 14, 15, 16, 17)
WARM_UP_RUNS = 1
MEASURED_RUNS = 5
P50_PERCENT = 50.0
P95_PERCENT = 95.0
COLUMNS = 4
LEFT_MARGIN_IN_POINTS = 40.0
TOP_MARGIN_IN_POINTS = 50.0
CONTROL_WIDTH_IN_POINTS = 330.0
CONTROL_HEIGHT_IN_POINTS = 60.0
COLUMN_STEP_IN_POINTS = 350.0
ROW_STEP_IN_POINTS = 80.0
TEXT_INSET_IN_POINTS = 24.0
WINDOW_WIDTH_IN_POINTS = 1460
WINDOW_HEIGHT_IN_POINTS = 1040
MILD_FILL = (248, 248, 248)
MILD_OUTLINE = (196, 196, 196)
MILD_TEXT_COLOR = (126, 126, 126)


@dataclass(frozen=True)
class RowStyle:
    font_size_in_points: int
    is_mild_contrast: bool


@dataclass(frozen=True)
class LabelCase:
    label: str
    font_size_in_points: int
    is_mild_contrast: bool


@dataclass(frozen=True)
class LabelEvaluation:
    exact_recall: float
    folded_recall: float
    unexpected_tokens: int


@dataclass(frozen=True)
class ModeSummary:
    exact_recall: float
    folded_recall: float
    unexpected_tokens: int
    median_ms: float
    p95_ms: float


@dataclass(frozen=True)
class MatrixSummary:
    measured_runs: int
    warm_up_runs: int
    label_count: int
    scale: int
    image_width: int
    image_height: int
    languages: tuple[str, ...]
    modes: dict[str, ModeSummary]


class Reader(Protocol):
    def __call__(self, image: object, languages: Sequence[str] | None = None,
                 min_confidence: float = 0.4, max_words_per_line: int = 8,
                 level: str = "accurate") -> list[tuple[str, list[float]]]:
        """Read text and boxes from one synthetic window image."""


@dataclass(frozen=True)
class MatrixSetup:
    runs: int = MEASURED_RUNS
    warm_up_runs: int = WARM_UP_RUNS
    window: SyntheticWindow | None = None
    read: Reader = read_text


LABEL_ROWS: tuple[tuple[str, ...], ...] = (
    ("Send", "Enviar", "Save", "Guardar"),
    ("Delete", "Eliminar", "Cancel", "Cancelar"),
    ("Search", "Buscar", "Share", "Compartir"),
    ("Download", "Descargar", "Settings", "Configuración"),
    ("Información", "Añadir", "Iniciar sesión", "Cerrar sesión"),
    ("Contraseña", "Notificación", "Categoría", "Búsqueda"),
    ("Siguiente", "Atrás", "¿Qué es esto?", "Preferencias"),
    ("Save as", "Send now", "Delete account", "Cancel subscription"),
    ("Guardar como", "Enviar ahora", "Eliminar cuenta", "Cancelar suscripción"),
    ("Ok", "No", "Sí", "Yes"),
    ("Add", "Pay", "Go", "Más"),
    ("WhatsApp", "YouTube", "iCloud", "PayPal"),
)
ROW_STYLES = tuple(RowStyle(size, False) for size in FONT_SIZES_IN_POINTS) + tuple(
    RowStyle(size, True) for size in FONT_SIZES_IN_POINTS
)
LABEL_CASES = tuple(
    LabelCase(label, ROW_STYLES[row_index].font_size_in_points, ROW_STYLES[row_index].is_mild_contrast)
    for row_index, labels in enumerate(LABEL_ROWS)
    for label in labels
)
LABELS = tuple(case.label for case in LABEL_CASES)
LIGHT = retina.PALETTES[retina.LIGHT_CONTRAST]
NORMAL_COLORS = (LIGHT.control_fill, LIGHT.control_outline, LIGHT.text_color)
MILD_COLORS = (MILD_FILL, MILD_OUTLINE, MILD_TEXT_COLOR)


def render_matrix_picture() -> Image.Image:
    """Draw the synthetic Retina label matrix in memory."""
    width = WINDOW_WIDTH_IN_POINTS * retina.SCALE
    height = WINDOW_HEIGHT_IN_POINTS * retina.SCALE
    picture = Image.new("RGB", (width, height), LIGHT.background)
    pen = ImageDraw.Draw(picture)
    for row_index in range(len(LABEL_ROWS)):
        _draw_row(pen, row_index)

    return picture


def build_matrix_window() -> SyntheticWindow:
    """Build the synthetic Retina label matrix as an in-memory Core Graphics image."""
    picture = render_matrix_picture()
    bitmap, image = retina._memory_image(picture)

    return SyntheticWindow(image=image, bitmap=bitmap, expected_labels=LABELS)


def evaluate_labels(expected_labels: Sequence[str], found: Sequence[tuple[str, list[float]]]) -> LabelEvaluation:
    """Score one recognition result against the expected labels."""
    if not expected_labels:
        raise ValueError("expected_labels must not be empty")

    expected = tuple(" ".join(label.split()) for label in expected_labels)
    recognized = tuple(" ".join(text.split()) for text, _ in found if text.strip())
    exact = set(recognized)
    folded = {fold(text) for text in recognized}
    exact_matches = sum(1 for label in expected if label in exact)
    folded_matches = sum(1 for label in expected if fold(label) in folded)
    unexpected = _unexpected_tokens(expected, recognized)

    return LabelEvaluation(
        exact_recall=round(exact_matches / len(expected), 4),
        folded_recall=round(folded_matches / len(expected), 4),
        unexpected_tokens=len(unexpected),
    )


def run_matrix(setup: MatrixSetup = MatrixSetup()) -> MatrixSummary:
    """Run the synthetic label matrix OCR evaluation."""
    window = setup.window if setup.window is not None else build_matrix_window()

    return measure_matrix(window, setup)


def measure_matrix(window: SyntheticWindow, setup: MatrixSetup = MatrixSetup()) -> MatrixSummary:
    """Measure recall, unexpected tokens and latency of both OCR modes on one matrix window."""
    _validate_setup(window, setup)
    modes = {level: _measure_mode(window, setup, level) for level in MODES}

    return MatrixSummary(
        measured_runs=setup.runs,
        warm_up_runs=setup.warm_up_runs,
        label_count=len(window.expected_labels),
        scale=retina.SCALE,
        image_width=WINDOW_WIDTH_IN_POINTS * retina.SCALE,
        image_height=WINDOW_HEIGHT_IN_POINTS * retina.SCALE,
        languages=LANGUAGES,
        modes=modes,
    )


def main(argv: Sequence[str] | None = None, *, setup: MatrixSetup | None = None) -> int:
    """Print the label matrix summary as concise JSON."""
    parser = _parser()
    options = parser.parse_args(argv)
    if options.runs < 1:
        parser.error("--runs must be at least 1")
    selected = replace(setup if setup is not None else MatrixSetup(), runs=options.runs)
    summary = run_matrix(selected)
    print(json.dumps(asdict(summary), ensure_ascii=False))

    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m benchmark.label_matrix",
        description="Measure local macOS Vision OCR on a synthetic Retina matrix of English and Spanish labels.",
    )
    parser.add_argument("--runs", type=int, default=MEASURED_RUNS, help="measured runs per OCR mode")
    parser.add_argument("--json", action="store_true", help="print the summary as JSON (the default)")

    return parser


def _validate_setup(window: SyntheticWindow, setup: MatrixSetup) -> None:
    if setup.warm_up_runs < 0:
        raise ValueError("warm_up_runs must not be negative")
    if setup.runs < 1:
        raise ValueError("runs must be at least one")
    if not window.expected_labels:
        raise ValueError("expected_labels must not be empty")


def _measure_mode(window: SyntheticWindow, setup: MatrixSetup, level: str) -> ModeSummary:
    _warm_up(window.image, setup, level)
    found, timings_ms = _run_reads(window.image, setup, level)
    evaluation = evaluate_labels(window.expected_labels, found)

    return ModeSummary(
        exact_recall=evaluation.exact_recall,
        folded_recall=evaluation.folded_recall,
        unexpected_tokens=evaluation.unexpected_tokens,
        median_ms=_percentile(timings_ms, P50_PERCENT),
        p95_ms=_percentile(timings_ms, P95_PERCENT),
    )


def _warm_up(image: object, setup: MatrixSetup, level: str) -> None:
    for _ in range(setup.warm_up_runs):
        _read_level(setup, image, level)


def _run_reads(image: object, setup: MatrixSetup, level: str) -> tuple[list[tuple[str, list[float]]], list[float]]:
    timings_ms: list[float] = []
    found: list[tuple[str, list[float]]] = []
    for _ in range(setup.runs):
        started = time.perf_counter()
        found = _read_level(setup, image, level)
        timings_ms.append((time.perf_counter() - started) * 1000.0)

    return found, timings_ms


def _read_level(setup: MatrixSetup, image: object, level: str) -> list[tuple[str, list[float]]]:
    return setup.read(image, LANGUAGES, MIN_CONFIDENCE, MAX_WORDS_PER_LINE, level)


def _tokens(text: str) -> list[str]:
    return re.findall(r"\w+", fold(text))


def _unexpected_tokens(expected: Sequence[str], recognized: Sequence[str]) -> set[str]:
    expected_tokens = {token for label in expected for token in _tokens(label)}
    recognized_tokens = {token for text in recognized for token in _tokens(text)}

    return recognized_tokens - expected_tokens


def _percentile(values: Sequence[float], percent: float) -> float:
    value = paired.percentile(values, percent)
    if value is None:
        raise ValueError("a percentile needs at least one measurement")

    return value


def _draw_row(pen: ImageDraw.ImageDraw, row_index: int) -> None:
    style = ROW_STYLES[row_index]
    fill, outline, text_color = MILD_COLORS if style.is_mild_contrast else NORMAL_COLORS
    font = ImageFont.truetype(retina.FONT_PATH, style.font_size_in_points * retina.SCALE)
    top = (TOP_MARGIN_IN_POINTS + row_index * ROW_STEP_IN_POINTS) * retina.SCALE
    for column, label in enumerate(LABEL_ROWS[row_index]):
        left = (LEFT_MARGIN_IN_POINTS + column * COLUMN_STEP_IN_POINTS) * retina.SCALE
        width = CONTROL_WIDTH_IN_POINTS * retina.SCALE
        height = CONTROL_HEIGHT_IN_POINTS * retina.SCALE
        box = [left, top, left + width, top + height]
        radius = retina.CORNER_RADIUS_IN_POINTS * retina.SCALE
        border = round(retina.BORDER_WIDTH_IN_POINTS * retina.SCALE)
        pen.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=border)
        position = (left + TEXT_INSET_IN_POINTS * retina.SCALE, top + height / 2)
        pen.text(position, label, fill=text_color, font=font, anchor="lm")


if __name__ == "__main__":
    raise SystemExit(main())
