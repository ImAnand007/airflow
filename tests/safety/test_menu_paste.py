from __future__ import annotations

from collections.abc import Iterator

import pytest
from tests.support.clipboard_guard import ClipboardGuard
from tests.safety.menu_paste_support import (
    APP,
    TERMINAL,
    FakeHost,
    FakeReader,
    PressingExecutor,
    RecordingConfirmer,
    _run,
    element,
    snapshot,
)

from runtime import host, pastecontrols, pasteguard, safety
from runtime import target as command_target
from runtime.actions import parse_line
from runtime.axtree import Element
from runtime.executor import DONE, FAILED, REFUSED, STALE


@pytest.fixture
def environment() -> Iterator[tuple[ClipboardGuard, dict[str, object]]]:
    clipboard = ClipboardGuard()
    clipboard.set("hola")
    state: dict[str, object] = {"secure": False, "error": None}
    host.set_host(FakeHost(clipboard, state))
    try:
        yield clipboard, state
    finally:
        command_target.clear()
        host.set_host(None)


@pytest.mark.parametrize("line", ["press #1", "menu #1", "open #1"])
@pytest.mark.parametrize("label", ["Paste", "Edit > Paste", "Editar > Pegar", "Pegar",
                                   "Paste and Match Style"])
def test_explicit_paste_controls_and_menus_are_paste_actions(line: str, label: str) -> None:
    target = element(label, handle="paste")

    assert pasteguard.is_paste_action(parse_line(line), target)
    assert pastecontrols.is_paste_action(parse_line(line), target)


@pytest.mark.parametrize("shortcut", ["cmd+v", "command+v"])
def test_menu_shortcut_equivalents_for_paste_are_paste_actions(shortcut: str) -> None:
    target = element("Duplicate", role="AXMenuItem", kind="menu", shortcut=shortcut)

    assert pastecontrols.is_paste_element(target)
    assert pasteguard.is_paste_action(parse_line("press #1"), target)


@pytest.mark.parametrize("label", ["Paste link", "Paste options", "Show Paste Options",
                                   "Paste from clipboard", "Pegar enlace", "Copiar y pegar"])
def test_labels_merely_containing_paste_are_not_paste_controls(label: str) -> None:
    target = Element(id=1, role="AXButton", kind="button", label=label, handle="button")

    assert not pastecontrols.is_paste_element(target)
    assert not pasteguard.is_paste_action(parse_line("press #1"), target)


@pytest.mark.parametrize("role,kind", [("AXStaticText", "text"), ("AXTextArea", "textarea"),
                                       ("AXTextField", "textfield")])
def test_document_text_labelled_paste_is_not_a_paste_control(role: str, kind: str) -> None:
    target = Element(id=1, role=role, kind=kind, label="Paste", handle="text")

    assert not pastecontrols.is_paste_element(target)
    assert not pasteguard.is_paste_action(parse_line("press #1"), target)


def test_enter_on_a_focused_paste_control_is_a_paste_action() -> None:
    focused = element("Paste", role="AXMenuItem", kind="menuitem", focused=True)

    assert pasteguard.is_paste_action(parse_line("key enter"), snapshot=snapshot(focused))
    assert not pasteguard.is_paste_action(parse_line("key enter"), snapshot=snapshot())


def test_paste_menu_item_in_a_terminal_needs_terminal_confirmation() -> None:
    target = element("Edit > Paste", handle="paste", id=2)

    risk = safety.classify(parse_line("press #2"), snapshot(target, app=TERMINAL))

    assert risk is not None and risk.kind == "terminal"
    assert safety.classify(parse_line("press #2"), snapshot(element("Cerrar", id=2), app=TERMINAL)) is None


def test_paste_menu_item_with_a_focused_secure_field_needs_credentials_confirmation() -> None:
    field = Element(id=1, role="AXTextField", kind="securefield", label="PIN", focused=True, secure=True)
    target = element("Paste", handle="paste", id=2, kind="menuitem")

    risk = safety.classify(parse_line("press #2"), snapshot(field, target))

    assert risk is not None and risk.kind == "credentials"


@pytest.mark.parametrize("label", ["Edit > Paste", "Editar > Pegar"])
def test_press_paste_menu_item_in_terminal_asks_and_presses_the_menu_item(
        environment: tuple[ClipboardGuard, dict[str, object]], label: str) -> None:
    target = element(label, handle="paste", id=2)

    result, executor, confirmer = _run(environment, "press #2", [target], app=TERMINAL)

    assert result.status == DONE and result.action == "press #2"
    assert [risk.kind for risk in confirmer.questions] == ["terminal"]
    assert executor.presses == [] and executor.pressed == ["press #2"]


def test_denied_paste_menu_item_in_terminal_is_not_pressed(
        environment: tuple[ClipboardGuard, dict[str, object]]) -> None:
    target = element("Edit > Paste", handle="paste", id=2)

    result, executor, confirmer = _run(environment, "press #2", [target], answer=False, app=TERMINAL)

    assert (result.status, result.risk) == (REFUSED, "terminal")
    assert [risk.kind for risk in confirmer.questions] == ["terminal"]
    assert executor.presses == [] and executor.pressed == []


def test_context_menu_paste_with_secure_field_asks_credentials_and_presses_the_menu_item(
        environment: tuple[ClipboardGuard, dict[str, object]]) -> None:
    field = Element(id=1, role="AXTextField", kind="securefield", label="PIN", focused=True, secure=True)
    target = element("Paste", handle="paste", id=2, role="AXMenuItem", kind="menuitem")

    result, executor, confirmer = _run(environment, "press #2", [field, target])

    assert result.status == DONE
    assert [risk.kind for risk in confirmer.questions] == ["credentials"]
    assert executor.presses == [] and executor.pressed == ["press #2"]


def test_context_menu_paste_with_changed_clipboard_revision_is_not_pressed(
        environment: tuple[ClipboardGuard, dict[str, object]]) -> None:
    clipboard, _state = environment
    field = Element(id=1, role="AXTextField", kind="securefield", label="PIN", focused=True, secure=True)
    target = element("Paste", handle="paste", id=2, role="AXMenuItem", kind="menuitem")

    result, executor, _confirmer = _run(
        environment, "press #2", [field, target], after=lambda: clipboard.set("otro"))

    assert (result.status, result.detail) == (STALE, pasteguard.CHANGED)
    assert executor.presses == [] and executor.pressed == []


@pytest.mark.parametrize("line,key", [("key enter", "enter"), ("key space", "space")])
def test_activation_on_a_focused_paste_menu_item_under_secure_input_asks_credentials(
        environment: tuple[ClipboardGuard, dict[str, object]], line: str, key: str) -> None:
    _clipboard, state = environment
    state["secure"] = True
    focused = element("Paste", role="AXMenuItem", kind="menuitem", focused=True)

    result, executor, confirmer = _run(environment, line, [focused])

    assert result.status == DONE
    assert [risk.kind for risk in confirmer.questions] == ["credentials"]
    assert executor.presses == [key] and executor.pressed == []


@pytest.mark.parametrize("line,key", [("key enter", "enter"), ("key space", "space")])
def test_activation_on_a_focused_paste_menu_item_in_a_terminal_asks_terminal(
        environment: tuple[ClipboardGuard, dict[str, object]], line: str, key: str) -> None:
    focused = element("Editar > Pegar", role="AXMenuItem", kind="menuitem", focused=True)

    result, executor, confirmer = _run(environment, line, [focused], app=TERMINAL)

    assert result.status == DONE
    assert [risk.kind for risk in confirmer.questions] == ["terminal"]
    assert executor.presses == [key] and executor.pressed == []


@pytest.mark.parametrize("line", ["press #2", "menu #2", "open #2"])
def test_context_menu_paste_without_verified_focus_is_refused(
        environment: tuple[ClipboardGuard, dict[str, object]], line: str) -> None:
    target = element("Paste", handle="paste", id=2, role="AXMenuItem", kind="menuitem", region="context")

    result, executor, _confirmer = _run(environment, line, [target], context_menu=True)

    assert (result.status, result.detail) == (REFUSED, pasteguard.UNVERIFIED)
    assert executor.presses == [] and executor.pressed == []


@pytest.mark.parametrize("line", ["key enter", "key space"])
def test_context_menu_paste_activation_without_verified_focus_is_refused(
        environment: tuple[ClipboardGuard, dict[str, object]], line: str) -> None:
    focused = element("Paste", role="AXMenuItem", kind="menuitem", focused=True, region="context")

    result, executor, _confirmer = _run(environment, line, [focused], context_menu=True)

    assert (result.status, result.detail) == (REFUSED, pasteguard.UNVERIFIED)
    assert executor.presses == [] and executor.pressed == []


def test_context_menu_paste_in_terminal_is_refused_after_approval(
        environment: tuple[ClipboardGuard, dict[str, object]]) -> None:
    target = element("Paste", handle="paste", id=2, role="AXMenuItem", kind="menuitem", region="context")

    result, executor, confirmer = _run(environment, "press #2", [target], app=TERMINAL, context_menu=True)

    assert (result.status, result.risk) == (REFUSED, "terminal")
    assert [risk.kind for risk in confirmer.questions] == ["terminal"]
    assert executor.presses == [] and executor.pressed == []


def test_context_menu_paste_with_verified_editable_focus_presses_the_menu_item(
        environment: tuple[ClipboardGuard, dict[str, object]]) -> None:
    field = Element(id=1, role="AXTextField", kind="textfield", label="Body", focused=True)
    target = element("Paste", handle="paste", id=2, role="AXMenuItem", kind="menuitem", region="context")

    result, executor, _confirmer = _run(environment, "press #2", [field, target], context_menu=True)

    assert result.status == DONE
    assert executor.presses == [] and executor.pressed == ["press #2"]


def test_failed_paste_menu_press_does_not_fall_back_to_a_keyboard_shortcut(
        environment: tuple[ClipboardGuard, dict[str, object]]) -> None:
    target = element("Edit > Paste", handle="paste", id=2)
    reader = FakeReader({"paste": {"AXRole": "AXMenuItem", "AXTitle": "Paste", "AXEnabled": True}}, APP)
    reader.ax.AS.error = -25200
    executor = PressingExecutor(reader, RecordingConfirmer())

    result = executor.run(parse_line("press #2"), snapshot(target), "en")

    assert result.status == FAILED
    assert executor.presses == []


def test_paste_button_under_secure_focus_asks_confirmation_without_shortcut_emulation(
        environment: tuple[ClipboardGuard, dict[str, object]]) -> None:
    field = Element(id=1, role="AXTextField", kind="textfield", label="PIN", focused=True, secure=True)
    target = Element(id=2, role="AXButton", kind="button", label="Paste", handle="paste")

    result, executor, confirmer = _run(environment, "press #2", [field, target])

    assert result.status == DONE
    assert [risk.kind for risk in confirmer.questions] == ["credentials"]
    assert executor.presses == [] and executor.pressed == ["press #2"]


def test_unrelated_paste_like_button_does_not_ask_or_emulate_a_shortcut(
        environment: tuple[ClipboardGuard, dict[str, object]]) -> None:
    field = Element(id=1, role="AXTextField", kind="textfield", label="PIN", focused=True, secure=True)
    target = Element(id=2, role="AXButton", kind="button", label="Paste link", handle="paste")

    result, executor, confirmer = _run(environment, "press #2", [field, target])

    assert result.status == DONE
    assert confirmer.questions == []
    assert executor.presses == [] and executor.pressed == ["press #2"]
