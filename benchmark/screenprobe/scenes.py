from __future__ import annotations

from dataclasses import dataclass
from textwrap import wrap

from PIL import Image, ImageDraw

from benchmark.screenprobe.drawing import (
    Box,
    Button,
    Caption,
    Color,
    Font,
    draw_button,
    draw_caption,
    load_font,
)
from benchmark.screenprobe.labels import (
    DialogLabels,
    FilesLabels,
    MailLabels,
    TasksLabels,
    load_languages,
)

WIDTH = 384
HEIGHT = 256
TITLE_BAR_HEIGHT = 26
FONT: Font = load_font()


@dataclass(frozen=True)
class Case:
    name: str
    previous: Image.Image
    current: Image.Image
    dialog: bool


@dataclass(frozen=True)
class _Theme:
    sidebar: Color
    sidebar_ink: Color
    canvas: Color
    bar: Color
    accent: Color
    ink: Color
    muted: Color
    card: Color
    highlight: Color
    highlight_ink: Color


@dataclass(frozen=True)
class _TaskState:
    selected_index: int | None
    checked_index: int | None


@dataclass(frozen=True)
class _Modal:
    labels: DialogLabels
    box: Box
    title_bar: Color
    panel: Color
    accent: Color
    stacked: bool


_BLUE_MAIL = _Theme((29, 49, 82), (255, 255, 255), (244, 247, 252), (37, 65, 110), (59, 130, 246),
                    (17, 24, 39), (100, 116, 139), (255, 255, 255), (219, 234, 254), (30, 64, 175))
_SAND_FILES = _Theme((240, 226, 204), (55, 35, 20), (255, 251, 244), (120, 72, 38), (180, 83, 9),
                     (55, 35, 20), (120, 100, 85), (255, 255, 255), (254, 215, 170), (120, 53, 15))
_MINT_TASKS = _Theme((19, 78, 74), (255, 255, 255), (240, 253, 250), (13, 100, 95), (13, 148, 136),
                     (17, 52, 50), (75, 120, 116), (255, 255, 255), (153, 246, 228), (17, 94, 89))
_TEAL_MAIL = _Theme((15, 61, 62), (255, 255, 255), (241, 250, 249), (20, 83, 84), (13, 148, 136),
                    (18, 45, 46), (85, 120, 120), (255, 255, 255), (204, 251, 241), (17, 94, 89))
_SLATE_FILES = _Theme((51, 65, 85), (255, 255, 255), (241, 245, 249), (30, 41, 59), (99, 102, 241),
                      (15, 23, 42), (100, 116, 139), (255, 255, 255), (224, 231, 255), (55, 48, 163))
_PEACH_TASKS = _Theme((120, 53, 15), (255, 255, 255), (255, 247, 237), (154, 52, 18), (234, 88, 12),
                      (67, 20, 7), (140, 95, 75), (255, 255, 255), (254, 186, 120), (124, 45, 18))


def cases() -> tuple[Case, ...]:
    """Build the six deterministic synthetic desktop pairs."""
    english, spanish = load_languages()
    save_base = _mail_desktop(english.mail, _BLUE_MAIL)
    delete_base = _files_desktop(spanish.files, _SAND_FILES, spanish.files.files)
    export_base = _tasks_desktop(english.tasks, _MINT_TASKS, _TaskState(None, None))
    unchanged = _mail_desktop(spanish.mail, _TEAL_MAIL)
    sidebar_before = _files_desktop(english.files, _SLATE_FILES, english.files.files)
    sidebar_after = _files_desktop(english.files, _SLATE_FILES,
                                   (english.files.archive, *english.files.files))
    selection_before = _tasks_desktop(spanish.tasks, _PEACH_TASKS, _TaskState(None, None))
    selection_after = _tasks_desktop(spanish.tasks, _PEACH_TASKS, _TaskState(1, 1))

    return (
        Case("dialog-save", save_base,
             _add_modal(save_base, _Modal(english.dialogs["save"], (72, 62, 312, 194),
                                          (30, 64, 175), (248, 250, 252), (37, 99, 235), False)),
             True),
        Case("dialog-delete", delete_base,
             _add_modal(delete_base, _Modal(spanish.dialogs["delete"], (64, 54, 320, 202),
                                            (126, 34, 90), (255, 247, 242), (190, 24, 93), True)),
             True),
        Case("dialog-export", export_base,
             _add_modal(export_base, _Modal(english.dialogs["export"], (78, 64, 306, 192),
                                            (15, 118, 110), (240, 253, 250), (13, 148, 136), False)),
             True),
        Case("unchanged", unchanged, unchanged.copy(), False),
        Case("sidebar-change", sidebar_before, sidebar_after, False),
        Case("selection-change", selection_before, selection_after, False),
    )


def _mail_desktop(labels: MailLabels, theme: _Theme) -> Image.Image:
    image = Image.new("RGB", (WIDTH, HEIGHT), theme.canvas)
    pen = ImageDraw.Draw(image)
    pen.rectangle((0, 0, 96, HEIGHT), fill=theme.sidebar)
    pen.rectangle((96, 0, WIDTH, 30), fill=theme.bar)
    draw_caption(pen, Caption((10, 9), labels.app, theme.card), FONT)
    draw_button(pen, Button((8, 30, 88, 50), labels.search, theme.card, theme.muted), FONT)
    for index, folder in enumerate(labels.folders):
        top = 64 + index * 24
        if index == 0:
            draw_button(pen, Button((8, top - 3, 88, top + 17), folder, theme.accent, theme.card), FONT)
        else:
            draw_caption(pen, Caption((14, top), folder, theme.sidebar_ink), FONT)
    draw_caption(pen, Caption((108, 8), labels.heading, theme.card), FONT)
    draw_button(pen, Button((302, 4, 374, 26), labels.compose, theme.accent, theme.card), FONT)
    for index, (subject, snippet) in enumerate(labels.rows):
        top = 40 + index * 66
        pen.rounded_rectangle((106, top, 372, top + 58), radius=5, fill=theme.card,
                              outline=theme.highlight, width=1)
        draw_caption(pen, Caption((116, top + 8), subject, theme.ink), FONT)
        draw_caption(pen, Caption((116, top + 28), snippet, theme.muted), FONT)
        draw_button(pen, Button((316, top + 8, 364, top + 27), labels.open_text,
                                theme.highlight, theme.highlight_ink), FONT)
    return image


def _files_desktop(labels: FilesLabels, theme: _Theme, sidebar_files: tuple[str, ...]) -> Image.Image:
    image = Image.new("RGB", (WIDTH, HEIGHT), theme.canvas)
    pen = ImageDraw.Draw(image)
    pen.rectangle((0, 0, WIDTH, 30), fill=theme.bar)
    pen.rectangle((0, 30, 128, HEIGHT), fill=theme.sidebar)
    draw_caption(pen, Caption((10, 8), labels.app, theme.card), FONT)
    for index, tab in enumerate(labels.tabs):
        left = 74 + index * 100
        fill, ink = (theme.accent, theme.card) if index == 0 else (theme.highlight, theme.highlight_ink)
        draw_button(pen, Button((left, 4, left + 96, 26), tab, fill, ink), FONT)
    for index, name in enumerate(sidebar_files):
        top = 42 + index * 28
        fill, ink = (theme.accent, theme.card) if index == 0 else (theme.sidebar, theme.sidebar_ink)
        draw_button(pen, Button((8, top - 2, 120, top + 18), name, fill, ink), FONT)
    pen.rounded_rectangle((140, 42, 372, 244), radius=6, fill=theme.card, outline=theme.highlight,
                          width=1)
    draw_caption(pen, Caption((152, 54), labels.heading, theme.ink), FONT)
    pen.line((152, 78, 360, 78), fill=theme.highlight, width=2)
    for index, line in enumerate(labels.lines):
        draw_caption(pen, Caption((152, 90 + index * 18), line, theme.muted), FONT)
    draw_button(pen, Button((190, 208, 264, 232), labels.share, theme.highlight, theme.highlight_ink), FONT)
    draw_button(pen, Button((276, 208, 360, 232), labels.save, theme.accent, theme.card), FONT)
    return image


def _tasks_desktop(labels: TasksLabels, theme: _Theme, state: _TaskState) -> Image.Image:
    image = Image.new("RGB", (WIDTH, HEIGHT), theme.canvas)
    pen = ImageDraw.Draw(image)
    pen.rectangle((0, 0, 112, HEIGHT), fill=theme.sidebar)
    pen.rectangle((112, 0, WIDTH, 32), fill=theme.bar)
    draw_caption(pen, Caption((10, 9), labels.app, theme.card), FONT)
    for index, group in enumerate(labels.groups):
        top = 44 + index * 24
        if index == 0:
            draw_button(pen, Button((8, top - 3, 104, top + 17), group, theme.accent, theme.card), FONT)
        else:
            draw_caption(pen, Caption((14, top), group, theme.sidebar_ink), FONT)
    draw_caption(pen, Caption((124, 9), labels.heading, theme.card), FONT)
    draw_button(pen, Button((238, 5, 292, 27), labels.filter_text, theme.card, theme.bar), FONT)
    draw_button(pen, Button((300, 5, 374, 27), labels.add, theme.accent, theme.card), FONT)
    for index, task in enumerate(labels.tasks):
        top = 44 + index * 48
        selected = state.selected_index == index
        fill = theme.highlight if selected else theme.card
        outline = theme.accent if selected else theme.highlight
        pen.rounded_rectangle((122, top, 372, top + 40), radius=5, fill=fill, outline=outline,
                              width=2 if selected else 1)
        checked = state.checked_index == index
        pen.rectangle((134, top + 13, 148, top + 27), outline=theme.accent, width=2,
                      fill=theme.accent if checked else theme.card)
        if checked:
            pen.line((137, top + 20, 140, top + 23), fill=theme.card, width=2)
            pen.line((140, top + 23, 145, top + 17), fill=theme.card, width=2)
        draw_caption(pen, Caption((158, top + 12), task, theme.ink), FONT)
        if selected:
            draw_button(pen, Button((298, top + 8, 364, top + 29), labels.complete, theme.accent, theme.card), FONT)
    draw_caption(pen, Caption((124, 232), labels.details, theme.muted), FONT)
    return image


def _add_modal(previous: Image.Image, modal: _Modal) -> Image.Image:
    current = previous.copy()
    pen = ImageDraw.Draw(current)
    left, top, right, bottom = modal.box
    pen.rectangle((left + 4, top + 5, right + 5, bottom + 5), fill=(15, 23, 42))
    pen.rounded_rectangle(modal.box, radius=8, fill=modal.panel, outline=modal.accent, width=2)
    pen.rectangle((left + 2, top + 2, right - 2, top + TITLE_BAR_HEIGHT), fill=modal.title_bar)
    pen.rounded_rectangle(modal.box, radius=8, outline=modal.accent, width=2)
    draw_caption(pen, Caption((left + 12, top + 7), modal.labels.title, (255, 255, 255)), FONT)
    for index, line in enumerate(wrap(modal.labels.message, width=30)):
        draw_caption(pen, Caption((left + 14, top + TITLE_BAR_HEIGHT + 12 + index * 16), line, modal.accent), FONT)
    _draw_modal_buttons(pen, modal)
    return current


def _draw_modal_buttons(pen: ImageDraw.ImageDraw, modal: _Modal) -> None:
    _, _, right, bottom = modal.box
    white = (255, 255, 255)
    if modal.stacked:
        draw_button(pen, Button((right - 152, bottom - 60, right - 16, bottom - 36),
                                modal.labels.primary, modal.accent, white), FONT)
        draw_button(pen, Button((right - 152, bottom - 30, right - 16, bottom - 6),
                                modal.labels.secondary, modal.panel, modal.accent), FONT)
        return
    primary_left = right - 88
    secondary_left = primary_left - 86
    draw_button(pen, Button((primary_left, bottom - 36, right - 14, bottom - 12),
                            modal.labels.primary, modal.accent, white), FONT)
    draw_button(pen, Button((secondary_left, bottom - 36, primary_left - 8, bottom - 12),
                            modal.labels.secondary, modal.panel, modal.accent), FONT)
