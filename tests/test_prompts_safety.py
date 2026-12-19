from collections.abc import Iterable

from runtime.actions import parse_line
from runtime.axtree import Element, Snapshot
from runtime.safety import Risk, action_fingerprint, classify, question


def snap(bundle: str = "com.apple.Safari", elements: Iterable[Element] = (), window: str = "") -> Snapshot:
    return Snapshot(app={"name": "App", "bundle_id": bundle, "pid": 1}, window=window, elements=list(elements))


def web_field(id_: int, label: str, **kw: object) -> Element:
    return Element(id=id_, role="AXTextField", kind="textfield", label=label, in_web=True, focused=True, **kw)


def search_combobox(id_: int, label: str = "Buscar", **kw: object) -> Element:
    kw.setdefault("subrole", "AXSearchField")
    kw.setdefault("region", "search")
    return Element(id=id_, role="AXComboBox", kind="searchfield", label=label, in_web=True, focused=True, **kw)


def kind(line: str, screen: Snapshot | None) -> str | None:
    action = parse_line(line)
    assert action is not None
    risk = classify(action, screen)

    return risk.kind if risk else None


# ------------------------------------------ Enter on a page field is a submit until proven otherwise
def test_enter_in_a_web_field_in_main_still_asks_to_send() -> None:
    screen = snap(elements=[web_field(1, "Email", region="main")])

    assert kind("key enter", screen) == "send"


def test_enter_in_an_unfocused_web_field_still_asks_to_send() -> None:
    screen = snap(elements=[Element(1, "AXTextField", "textfield", "Nickname", in_web=True)])

    assert kind("key enter", screen) == "send"


def test_enter_on_a_multi_line_composer_still_asks_to_send() -> None:
    screen = snap(elements=[Element(1, "AXTextArea", "textarea", "Mensaje", in_web=True, focused=True)])

    assert kind("key enter", screen) == "send"


def test_enter_in_a_web_form_field_still_asks_to_send() -> None:
    screen = snap(elements=[web_field(1, "Email", region="form")])

    assert kind("key enter", screen) == "send"


def test_enter_in_a_verified_search_field_stays_harmless() -> None:
    screen = snap(elements=[Element(1, "AXSearchField", "searchfield", "Buscar", in_web=True, focused=True)])

    assert kind("key enter", screen) is None


# ------------------------------------------ a validated search combo box is a search, not a submit
def test_enter_in_a_validated_search_combo_box_stays_harmless() -> None:
    screen = snap(elements=[search_combobox(1)])

    assert kind("key enter", screen) is None


def test_enter_in_a_search_combo_box_outside_the_search_region_still_asks_to_send() -> None:
    screen = snap(elements=[search_combobox(1, region="main")])

    assert kind("key enter", screen) == "send"


def test_a_plain_web_combo_box_never_becomes_a_search() -> None:
    screen = snap(elements=[Element(1, "AXComboBox", "combobox", "Buscar", region="search", in_web=True, focused=True)])

    assert kind("key enter", screen) == "send"


def test_enter_in_a_search_combo_box_without_the_search_subrole_still_asks_to_send() -> None:
    screen = snap(elements=[search_combobox(1, subrole="")])

    assert kind("key enter", screen) == "send"


def test_enter_in_a_disabled_search_combo_box_still_asks_to_send() -> None:
    screen = snap(elements=[search_combobox(1, enabled=False)])

    assert kind("key enter", screen) == "send"


def test_enter_in_an_offscreen_search_combo_box_still_asks_to_send() -> None:
    screen = snap(elements=[search_combobox(1, offscreen=True)])

    assert kind("key enter", screen) == "send"


def test_enter_in_a_search_combo_box_read_from_pixels_still_asks_to_send() -> None:
    screen = snap(elements=[search_combobox(1, seen=True)])

    assert kind("key enter", screen) == "send"


def test_enter_in_a_search_combo_box_with_a_risky_label_still_asks_to_send() -> None:
    screen = snap(elements=[search_combobox(1, label="Delete")])

    assert kind("key enter", screen) == "send"


def test_enter_in_a_search_combo_box_in_a_form_still_asks_to_send() -> None:
    screen = snap(elements=[search_combobox(1, region="form")])

    assert kind("key enter", screen) == "send"


def test_enter_in_a_search_combo_box_on_a_checkout_page_is_still_a_payment() -> None:
    screen = snap(window="Checkout", elements=[search_combobox(1)])

    assert kind("key enter", screen) == "pay"


def test_enter_in_a_search_combo_box_in_a_messaging_app_still_asks_to_send() -> None:
    screen = snap(bundle="net.whatsapp.WhatsApp", elements=[search_combobox(1)])

    assert kind("key enter", screen) == "send"


def test_enter_in_a_search_combo_box_in_a_terminal_is_still_terminal() -> None:
    screen = snap(bundle="com.apple.Terminal", elements=[search_combobox(1)])

    assert kind("key enter", screen) == "terminal"


def test_enter_with_an_ambiguous_focus_in_a_search_combo_box_still_asks_to_send() -> None:
    screen = snap(elements=[search_combobox(1), web_field(2, "Email", region="main")])

    assert kind("key enter", screen) == "send"


def test_enter_without_a_snapshot_is_unknown_and_still_asks() -> None:
    assert kind("key enter", None) == "send"


# --------------------------------------------------------------- unchanged high-risk coverage
def test_enter_in_a_messaging_app_is_still_a_send() -> None:
    assert kind("key enter", snap(bundle="net.whatsapp.WhatsApp")) == "send"


def test_enter_in_a_terminal_is_still_a_terminal_action() -> None:
    assert kind("key enter", snap(bundle="com.apple.Terminal")) == "terminal"


def test_a_delete_control_is_still_asked_in_both_languages() -> None:
    for label in ("Eliminar", "Delete"):
        screen = snap(elements=[Element(1, "AXButton", "button", label)])

        assert kind("press #1", screen) == "delete", label


def test_typing_into_a_password_field_is_still_asked_in_both_languages() -> None:
    for label in ("Contraseña", "Password"):
        screen = snap(elements=[Element(1, "AXTextField", "textfield", label, secure=True)])

        assert kind('type #1 "x"', screen) == "credentials", label


def test_a_payment_on_a_checkout_page_is_still_asked_in_both_languages() -> None:
    for title, label in (("Finalizar compra", "Continuar"), ("Checkout", "Continue")):
        screen = snap(window=title, elements=[Element(1, "AXButton", "button", label, in_web=True)])

        assert kind("press #1", screen) == "pay", title


def test_a_drop_on_applications_is_still_an_install_in_both_languages() -> None:
    for folder in ("Aplicaciones", "Applications"):
        source = Element(1, "AXRow", "row", "Ejemplo.app", frame=[10, 10, 50, 30])
        destination = Element(2, "AXRow", "row", folder, frame=[110, 10, 50, 30])
        screen = Snapshot(app={"name": "Finder", "bundle_id": "com.apple.finder", "pid": 1},
                          elements=[source, destination])

        assert kind("drag #1 #2", screen) == "install", folder


def test_erasing_with_delete_in_a_focused_field_is_a_text_correction_and_asks_nothing() -> None:
    screen = snap(elements=[Element(1, "AXTextField", "textfield", "Nota", focused=True)])

    assert kind("key delete", screen) is None
    assert kind("key cmd+delete", screen) == "delete"


# --------------------------------------------------------------- the question, with its effect named
def test_typing_in_a_terminal_names_the_command_so_the_effect_is_not_hidden() -> None:
    screen = snap(bundle="com.apple.Terminal",
                  elements=[Element(1, "AXTextArea", "textarea", "zsh", focused=True)])

    harmless = classify(parse_line('type "ls"'), screen)
    dangerous = classify(parse_line('type "rm -rf ~"'), screen)

    assert "ls" in question(harmless, "en")
    assert "rm -rf ~" in question(dangerous, "en")
    assert question(harmless, "en") != question(dangerous, "en")


def test_typing_a_vault_secret_in_a_terminal_hides_the_value_but_names_the_target() -> None:
    screen = snap(bundle="com.apple.Terminal",
                  elements=[Element(1, "AXTextArea", "textarea", "zsh", focused=True)])

    risk = classify(parse_line('type "{secret.1}"'), screen)

    assert risk.kind == "terminal"
    for code in ("es", "en"):
        text = question(risk, code)
        assert "{secret.1}" not in text and "hunter2" not in text
        assert "***" in text and "Terminal" in text


def test_typing_into_a_password_field_never_names_the_typed_text() -> None:
    screen = snap(elements=[Element(1, "AXTextField", "textfield", "Contraseña", secure=True, focused=True)])

    risk = classify(parse_line('type "hunter2-secret"'), screen)

    assert risk.kind == "credentials"
    for code in ("es", "en"):
        assert "hunter2-secret" not in question(risk, code)


def test_the_composer_question_names_what_would_be_sent_in_both_languages() -> None:
    screen = snap(elements=[Element(1, "AXTextArea", "textarea", "Mensaje", in_web=True, focused=True)])

    risk = classify(parse_line("key enter"), screen)

    assert risk.kind == "send"
    for code in ("es", "en"):
        assert "Mensaje" in question(risk, code)


def test_an_account_control_question_names_the_control_and_not_a_password_field() -> None:
    for label, code in (("Crear cuenta", "es"), ("Create account", "en")):
        screen = snap(elements=[Element(1, "AXButton", "button", label, in_web=True)])

        risk = classify(parse_line("press #1"), screen)

        assert risk.kind == "credentials"
        text = question(risk, code)
        assert label in text
        assert "password field" not in text and "campo de contraseña" not in text


# --------------------------------------------------------------- one approval per effect
def test_a_send_approval_is_bound_to_the_field_that_would_submit() -> None:
    action = parse_line("key enter")
    risk = Risk("send", "Mensaje")
    first = snap(elements=[Element(1, "AXTextArea", "textarea", "Mensaje", in_web=True, focused=True, handle="h1")])
    other = snap(elements=[Element(1, "AXTextArea", "textarea", "Mensaje", in_web=True, focused=True, handle="h2")])

    assert action_fingerprint(action, first, risk) == action_fingerprint(action, first, risk)
    assert action_fingerprint(action, first, risk) != action_fingerprint(action, other, risk)
