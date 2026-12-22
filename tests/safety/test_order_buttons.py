from __future__ import annotations

import pytest

from runtime.safety import label_risk


@pytest.mark.parametrize("label", [
    "Hacer el pedido", "Hacer pedido", "Realizar el pedido", "Confirmar el pedido", "Finalizar la compra",
    "Tramitar pedido", "Place the order", "Place your order", "Complete order", "Order now",
])
def test_a_button_that_places_an_order_is_a_payment(label: str) -> None:
    assert label_risk(label) == "pay"


@pytest.mark.parametrize("label", [
    "Modificar el pedido", "Ver pedido", "Pedidos", "My orders", "Order by date", "Order details",
])
def test_a_control_about_an_order_that_places_none_is_not_a_payment(label: str) -> None:
    assert label_risk(label) is None
