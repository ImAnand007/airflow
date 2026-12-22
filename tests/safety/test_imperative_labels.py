from __future__ import annotations

import pytest

from runtime.actions import Action
from runtime.safety import classify, label_risk
from runtime.snapshot import Element, Snapshot


@pytest.mark.parametrize(
    ("label", "kind"),
    [
        ("Borrá", "delete"),
        ("Vaciá la papelera", "delete"),
        ("Mové a la papelera", "delete"),
        ("Empty Bin…", "delete"),
        ("Empty the Trash", "delete"),
        ("Suscribite", "pay"),
        ("Suscríbete", "pay"),
        ("Hacé tu pedido", "pay"),
        ("Realizar pago", "pay"),
        ("Make a payment", "pay"),
        ("Transferir", "pay"),
        ("Transfer", "pay"),
        ("Posteá", "send"),
        ("Creá tu cuenta", "credentials"),
        ("Create your account", "credentials"),
        ("Iniciá sesión con Google", "credentials"),
    ],
)
def test_a_risky_button_is_known_in_the_words_apps_write_on_it(label: str, kind: str) -> None:
    button = Element(1, "AXButton", "button", label)

    risk = classify(Action("press", target=1), Snapshot(app={}, elements=[button]))

    assert risk is not None and risk.kind == kind


@pytest.mark.parametrize(
    "label",
    ["Carpeta vacía", "Borradores", "Suscripciones", "Métodos de pago", "Payment methods", "Subscriptions",
     "Transferencias recientes", "File transfers", "Mis compras", "Tu cuenta"],
)
def test_a_button_that_only_shows_something_has_no_risk(label: str) -> None:
    assert label_risk(label) is None
