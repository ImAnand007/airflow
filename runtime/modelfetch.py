from __future__ import annotations

from typing import TYPE_CHECKING

from . import models

if TYPE_CHECKING:
    from .service import Service


def fetch_missing(service: Service) -> None:
    """Fetch missing models when a download address is configured, telling the client how far it is."""
    try:
        if not models.missing() or not models.base_url():
            return
        shown = [-1]

        def show(done: int, total: int, name: str) -> None:
            percent = done * 100 // max(1, total)
            if percent != shown[0]:
                shown[0] = percent
                service._emit("download", {"done": done, "total": total, "name": name})

        models.ensure(on_progress=show, should_stop=lambda: service._closed)
    except models.ModelsError as error:
        service._warn(f"the models could not be fetched ({error})")
    except Exception as error:  # noqa: BLE001  no network, a full disk: the start says so and goes on
        service._warn(f"the models could not be fetched ({type(error).__name__}: {error})")
    finally:
        service._emit("download", {"done": 0, "total": 0})
