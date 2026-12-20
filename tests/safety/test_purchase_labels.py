import pytest

from runtime.actions import Action
from runtime.safety import classify
from runtime.snapshot import Element, Snapshot


@pytest.mark.parametrize("label", [
    "Potvrdit a zaplatit", "Kinnita ost", "Vahvista ostos", "Dovrši kupovinu", "Conferma pagamento",
    "Apstiprināt pirkumu", "Betaling afronden", "Finalizează plata", "Підтвердити покупку",
    "Confirm card payment", "Confirmar el pago", "Conferma il pagamento", "Bevestig de betaling",
])
def test_payment_approval_needs_confirmation_without_window_context(label: str) -> None:
    button = Element(1, "AXButton", "button", label)
    snapshot = Snapshot(app={}, elements=[button])

    risk = classify(Action("press", target=1), snapshot)

    assert risk is not None and risk.kind == "pay"


@pytest.mark.parametrize("label", ["Confirm display size", "Payment history", "Mostrar factura", "View shopping cart"])
def test_neutral_navigation_does_not_confirm_a_purchase(label: str) -> None:
    button = Element(1, "AXButton", "button", label)
    snapshot = Snapshot(app={}, elements=[button])

    assert classify(Action("press", target=1), snapshot) is None
