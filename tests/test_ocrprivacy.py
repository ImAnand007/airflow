from __future__ import annotations

import pytest

from runtime import vision
from runtime.axtree import Element, Snapshot
from runtime.binding import Binding

FRAME = [100.0, 200.0, 1000.0, 800.0]
BOX = [0.1, 0.1, 0.4, 0.05]


def snap(elements: list[Element] | None = None, **fields) -> Snapshot:
    app = {"pid": 7, "bundle_id": "com.example.editor", "name": "Editor"}
    return Snapshot(app=app, elements=elements or [Element(1, "AXButton", "button", "Save")], **fields)


def grab(pid: int) -> tuple[object, list[float]]:
    return object(), FRAME


def augment(snapshot: Snapshot, found: list[tuple[str, list[float]]], **kwargs) -> int:
    return vision.augment(
        snapshot,
        grab=kwargs.pop("grab", grab),
        read=kwargs.pop("read", lambda image, *args: found),
        allowed=kwargs.pop("allowed", lambda: True),
    )


def test_normal_ocr_labels_are_still_attached_as_before() -> None:
    snapshot = snap()

    added = augment(snapshot, [("Inicio Monotributo", BOX), ("Monotributo", BOX)])

    assert added == 2
    assert [element.label for element in snapshot.elements if element.seen] == ["Inicio Monotributo", "Monotributo"]


@pytest.mark.parametrize(
    "text",
    [
        "Enter your password",
        "Password hint: first pet",
        "CVV",
        "Security code",
        "Card number 4111 1111 1111 1111",
        "4111-1111-1111-1111",
        "Private Browsing",
        "Incognito",
        "Contraseña",
        "Código de seguridad",
        "Navegación privada",
    ],
)
def test_sensitive_ocr_text_is_never_attached_to_the_snapshot(text: str) -> None:
    snapshot = snap()

    added = augment(snapshot, [("Safe button", BOX), (text, BOX)])

    assert added == 0
    assert not any(element.seen for element in snapshot.elements)
    assert text not in snapshot.serialize(private=False)


def test_sensitive_words_split_over_lines_are_rejected() -> None:
    snapshot = snap()

    added = augment(snapshot, [("Private", BOX), ("Browsing", BOX)])

    assert added == 0
    assert not any(element.seen for element in snapshot.elements)


def test_card_digits_split_over_lines_are_rejected() -> None:
    snapshot = snap()

    added = augment(snapshot, [("4111 1111", BOX), ("1111 1111", BOX)])

    assert added == 0
    assert not any(element.seen for element in snapshot.elements)


def test_a_sensitive_word_split_over_lines_is_rejected() -> None:
    snapshot = snap()

    added = augment(snapshot, [("Enter your pass", BOX), ("word hint", BOX)])

    assert added == 0


def test_a_short_sensitive_word_split_over_lines_is_rejected() -> None:
    snapshot = snap()

    added = augment(snapshot, [("CV", BOX), ("V", BOX)])

    assert added == 0


@pytest.mark.parametrize(
    "app,binding",
    [
        ({"pid": 7, "bundle_id": "com.apple.mail", "name": "Mail"}, None),
        ({"pid": 7, "bundle_id": "com.apple.Safari", "name": "Safari"},
         Binding("window", (), "page", "https://mail.google.com/mail/u/0/")),
    ],
)
def test_private_apps_and_sites_are_not_read_or_attached(app: dict, binding: Binding | None) -> None:
    snapshot = snap(binding=binding)
    snapshot.app = app
    calls = {"grabs": 0, "reads": 0}

    def counting_grab(pid: int) -> tuple[object, list[float]]:
        calls["grabs"] += 1
        return grab(pid)

    def counting_read(image: object, *args) -> list[tuple[str, list[float]]]:
        calls["reads"] += 1
        return [("Private content", BOX)]

    added = vision.augment(snapshot, grab=counting_grab, read=counting_read, allowed=lambda: True)

    assert added == 0 and calls == {"grabs": 0, "reads": 0}
    assert snapshot.elements[0].label == "Save" and not any(element.seen for element in snapshot.elements)


def test_a_snapshot_with_sensitive_content_is_not_augmented() -> None:
    snapshot = snap(window="Password settings")
    calls = {"grabs": 0}

    def counting_grab(pid: int) -> tuple[object, list[float]]:
        calls["grabs"] += 1
        return grab(pid)

    added = vision.augment(snapshot, grab=counting_grab, read=lambda image, *args: [("Safe", BOX)],
                           allowed=lambda: True)
    assert added == 0
    assert calls == {"grabs": 0}
    assert not any(element.seen for element in snapshot.elements)


def test_permission_revoked_after_grab_stops_before_reading_and_attaching() -> None:
    snapshot = snap()
    permission = {"allowed": True}
    calls = {"grabs": 0, "reads": 0}

    def revoking_grab(pid: int) -> tuple[object, list[float]]:
        calls["grabs"] += 1
        permission["allowed"] = False
        return grab(pid)

    def counting_read(image: object, *args) -> list[tuple[str, list[float]]]:
        calls["reads"] += 1
        return [("Safe", BOX)]

    added = vision.augment(snapshot, grab=revoking_grab, read=counting_read, allowed=lambda: permission["allowed"])

    assert added == 0 and calls == {"grabs": 1, "reads": 0}
    assert not any(element.seen for element in snapshot.elements)


def test_permission_revoked_while_reading_stops_before_attaching() -> None:
    snapshot = snap()
    permission = {"allowed": True}

    def revoking_read(image: object, *args) -> list[tuple[str, list[float]]]:
        permission["allowed"] = False
        return [("Safe", BOX)]

    added = vision.augment(snapshot, grab=grab, read=revoking_read, allowed=lambda: permission["allowed"])

    assert added == 0
    assert not any(element.seen for element in snapshot.elements)


def test_rejected_ocr_keeps_existing_local_elements_and_no_sensitive_cache() -> None:
    local = Element(2, "AXTextField", "textfield", "Notes")
    snapshot = snap([local])

    added = augment(snapshot, [("4111 1111 1111 1111", BOX)])

    assert added == 0
    assert snapshot.elements == [local]
    assert snapshot.serialize(private=False).count("Notes") == 1
    assert set(snapshot.stats["vision"]) == {"added", "ms"}
    assert "4111" not in repr(snapshot.stats)
