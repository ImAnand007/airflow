from __future__ import annotations

import copy

import pytest
import yaml
from PIL import Image, ImageChops, ImageDraw, ImageFont

from benchmark.screenprobe import drawing, labels, report, scenes

EXPECTED_SIZE = (384, 256)
EXPECTED_DIALOGS = {"dialog-save", "dialog-delete", "dialog-export"}
EXPECTED_NEGATIVES = {"unchanged", "sidebar-change", "selection-change"}


def test_cases_expose_six_distinct_rgb_desktop_pairs() -> None:
    pairs = scenes.cases()

    assert len(pairs) == 6
    assert all(isinstance(pair, scenes.Case) for pair in pairs)
    assert len({pair.name for pair in pairs}) == 6
    assert {pair.name for pair in pairs if pair.dialog} == EXPECTED_DIALOGS
    assert {pair.name for pair in pairs if not pair.dialog} == EXPECTED_NEGATIVES
    for pair in pairs:
        assert pair.previous.size == EXPECTED_SIZE
        assert pair.current.size == EXPECTED_SIZE
        assert pair.previous.mode == "RGB"
        assert pair.current.mode == "RGB"

    backgrounds = {pair.previous.tobytes() for pair in pairs}
    assert len(backgrounds) == 6


def test_dialog_cases_add_a_large_centered_popup() -> None:
    for pair in scenes.cases():
        if not pair.dialog:
            continue

        difference = ImageChops.difference(pair.previous, pair.current)
        box = difference.getbbox()

        assert box is not None
        left, top, right, bottom = box
        assert right - left >= 200
        assert bottom - top >= 120
        assert abs((left + right) / 2 - EXPECTED_SIZE[0] / 2) <= 8
        assert abs((top + bottom) / 2 - EXPECTED_SIZE[1] / 2) <= 8


def test_negative_cases_keep_their_expected_changed_regions() -> None:
    by_name = {pair.name: pair for pair in scenes.cases()}

    unchanged = by_name["unchanged"]
    assert unchanged.previous.tobytes() == unchanged.current.tobytes()

    sidebar = ImageChops.difference(by_name["sidebar-change"].previous,
                                    by_name["sidebar-change"].current)
    sidebar_box = sidebar.getbbox()
    assert sidebar_box is not None
    assert sidebar_box[2] <= 128

    selection = ImageChops.difference(by_name["selection-change"].previous,
                                      by_name["selection-change"].current)
    selection_box = selection.getbbox()
    assert selection_box is not None
    assert selection_box[0] >= 122
    assert selection_box[2] > selection_box[0]


def test_labels_file_supplies_matching_english_and_spanish_controls() -> None:
    document = yaml.safe_load(labels.LABELS_FILE.read_text(encoding="utf-8"))

    assert set(document) == {"en", "es"}
    assert _shape(document["en"]) == _shape(document["es"])
    visible_text = " ".join(_collect_strings(document)).casefold()
    assert "dialog" not in visible_text
    assert "modal" not in visible_text
    assert "popup" not in visible_text


def test_cases_are_deterministic_across_calls() -> None:
    first = scenes.cases()
    second = scenes.cases()

    first_pixels = [(pair.name, pair.previous.tobytes(), pair.current.tobytes()) for pair in first]
    second_pixels = [(pair.name, pair.previous.tobytes(), pair.current.tobytes())
                     for pair in second]

    assert first_pixels == second_pixels


def test_evaluate_scores_every_pair_once_with_all_report_fields() -> None:
    scored_pairs: list[tuple[bytes, bytes]] = []

    def fake_score(previous: Image.Image, current: Image.Image) -> float:
        scored_pairs.append((previous.tobytes(), current.tobytes()))
        return 0.75

    rows = report.evaluate(fake_score)
    expected = scenes.cases()

    assert len(rows) == 6
    assert len(scored_pairs) == 6
    for row, pair, scored in zip(rows, expected, scored_pairs):
        assert set(row) == {"name", "dialog", "probability", "elapsed_ms", "changed"}
        assert row["name"] == pair.name
        assert row["dialog"] is pair.dialog
        assert row["probability"] == 0.75
        assert isinstance(row["probability"], float)
        assert isinstance(row["elapsed_ms"], float)
        assert row["elapsed_ms"] >= 0.0
        assert scored == (pair.previous.tobytes(), pair.current.tobytes())


def test_evaluate_reports_change_gate_baseline() -> None:
    def fake_score(previous: Image.Image, current: Image.Image) -> float:
        return 0.0

    rows = report.evaluate(fake_score)
    changed_by_name = {row["name"]: row["changed"] for row in rows}

    assert changed_by_name == {
        "dialog-save": True,
        "dialog-delete": True,
        "dialog-export": True,
        "unchanged": False,
        "sidebar-change": True,
        "selection-change": True,
    }
    assert all(isinstance(value, bool) for value in changed_by_name.values())


def test_load_font_falls_back_when_loader_rejects_a_size() -> None:
    fallback = ImageFont.load_default()
    calls: list[dict[str, int]] = []

    def old_loader(**arguments: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
        calls.append(arguments)
        if arguments:
            raise TypeError("load_default() takes no keyword arguments")
        return fallback

    assert drawing.load_font(old_loader) is fallback
    assert calls == [{"size": 12}, {}]


def test_draw_button_and_caption_match_direct_pillow_drawing() -> None:
    font = drawing.load_font()
    button = drawing.Button((8, 10, 96, 34), "Save", (30, 64, 175), (255, 255, 255))
    caption = drawing.Caption((12, 44), "Synthetic caption", (17, 24, 39))
    rendered = Image.new("RGB", (128, 64), (240, 240, 240))
    pen = ImageDraw.Draw(rendered)
    drawing.draw_button(pen, button, font)
    drawing.draw_caption(pen, caption, font)
    expected = Image.new("RGB", (128, 64), (240, 240, 240))
    direct = ImageDraw.Draw(expected)
    direct.rounded_rectangle((8, 10, 96, 34), radius=4, fill=(30, 64, 175), outline=(30, 64, 175))
    direct.text(((8 + 96) / 2, (10 + 34) / 2), "Save", fill=(255, 255, 255), font=font, anchor="mm")
    direct.text((12, 44), "Synthetic caption", fill=(17, 24, 39), font=font)

    assert rendered.tobytes() == expected.tobytes()


def test_load_languages_validates_labels_into_typed_records() -> None:
    english, spanish = labels.load_languages()

    assert isinstance(english.mail, labels.MailLabels)
    assert isinstance(english.files, labels.FilesLabels)
    assert isinstance(english.tasks, labels.TasksLabels)
    assert isinstance(english.dialogs["save"], labels.DialogLabels)
    assert english.mail.rows[0] == ("Budget review", "Please check the updated figures.")
    assert english.files.files[0] == "Project brief"
    assert english.tasks.filter_text == "Filter"
    assert spanish.dialogs["delete"].primary == "Eliminar"


@pytest.mark.parametrize(
    ("section", "field", "replacement"),
    [
        ("en", None, ["not", "a", "mapping"]),
        ("en", ("mail", "app"), ""),
        ("es", ("files", "tabs"), "Recent"),
        ("en", ("mail", "rows"), [["only one label"]]),
        ("es", ("tasks", "tasks"), [""]),
        ("en", ("dialog_save", "title"), 7),
    ],
)
def test_parse_document_rejects_malformed_labels(
    section: str, field: tuple[str, ...] | None, replacement: object
) -> None:
    raw = yaml.safe_load(labels.LABELS_FILE.read_text(encoding="utf-8"))
    if field is None:
        raw = copy.deepcopy(raw)
        raw[section] = replacement
    else:
        target = raw[section]
        for key in field[:-1]:
            target = target[key]
        target[field[-1]] = replacement

    with pytest.raises(ValueError):
        labels.parse_document(raw)


def _shape(raw: object) -> object:
    if isinstance(raw, dict):
        return {key: _shape(value) for key, value in raw.items()}
    if isinstance(raw, list):
        return [_shape(entry) for entry in raw]
    return type(raw).__name__


def _collect_strings(raw: object) -> list[str]:
    if isinstance(raw, str):
        return [raw]
    if isinstance(raw, dict):
        return [text for value in raw.values() for text in _collect_strings(value)]
    if isinstance(raw, list):
        return [text for entry in raw for text in _collect_strings(entry)]
    return []
