from __future__ import annotations

from desktop.overlay.client import NullOverlay, Overlay
from runtime import wire
from runtime.cursor import overlay_has_virtual_cursor
from runtime.overlaybridge import OverlayBridge


def test_the_overlay_bridge_sends_the_cursor_ring_over_the_existing_protocol() -> None:
    sent: list[object] = []
    bridge = OverlayBridge(sent.append)

    bridge.ring([100, 50, 200, 30], "botón")

    record = sent[0]
    assert record == wire.Overlay("ring", frame=(100.0, 50.0, 200.0, 30.0), label="botón", ms=1200.0)
    assert wire.decode(wire.encode(record)) == record


def test_a_later_ring_replaces_the_target_without_an_extra_wire_field() -> None:
    sent: list[object] = []
    bridge = OverlayBridge(sent.append)

    bridge.ring([10, 20, 30, 40], "uno")
    bridge.ring([50, 60, 70, 80], "dos")

    assert sent == [
        wire.Overlay("ring", frame=(10.0, 20.0, 30.0, 40.0), label="uno", ms=1200.0),
        wire.Overlay("ring", frame=(50.0, 60.0, 70.0, 80.0), label="dos", ms=1200.0),
    ]


def test_only_the_client_bridge_advertises_the_virtual_cursor() -> None:
    assert overlay_has_virtual_cursor(OverlayBridge(lambda record: True)) is True
    assert overlay_has_virtual_cursor(Overlay()) is False
    assert overlay_has_virtual_cursor(NullOverlay()) is False
