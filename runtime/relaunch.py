from __future__ import annotations

from typing import TYPE_CHECKING

from . import failuretrace
from .typed_command import TypedCommandLease

if TYPE_CHECKING:
    from .realtime.task import DelegatedTask
    from .service import Service

STOPPED_COMMAND_POLL_IN_SECONDS = 0.05


def wait_for_stopped_command(service: Service) -> None:
    """Hold a pending restart until a stopped command has let go, so clearing its stop never revives it."""
    flag = getattr(service, "stop_flag", None)
    lease = TypedCommandLease(service.live)
    while flag is not None and flag.is_set() and not service._stopped.is_set():
        if service._restart_revision is None or lease.acquire():
            break
        service._stopped.wait(STOPPED_COMMAND_POLL_IN_SECONDS)

    lease.release()


def carry_restart_past_task(service: Service, task: DelegatedTask | None) -> None:
    """Keep a pending restart when the first stop after it is the one its conversation set to end its own task."""
    with service._lock:
        revision = service._restart_revision
        if revision is None or task is None or not task.has_set_stop(revision + 1):
            return

        service._restart_revision = revision + 1


def take_restart(service: Service) -> bool:
    """Consume the pending restart under the service lock; False when a newer stop replaced it."""
    revision, service._restart_revision = service._restart_revision, None
    flag = getattr(service, "stop_flag", None)
    if revision is None or flag is None or service._closed or service._stopped.is_set():
        return False

    return flag.revision() == revision and flag.clear_if_current(revision) and not flag.is_set()


class SecondChance:
    def __init__(self, service: Service) -> None:
        """Give a listener that failed for no known reason one more start, never two."""
        self._service = service
        self._is_taken = False

    def take(self, error: Exception) -> None:
        """Tell the failure and leave a restart pending, which a newer stop still ends like one of the settings."""
        service = self._service
        failuretrace.record("listener", error)
        service._emit("error", {"message": type(error).__name__})
        flag = getattr(service, "stop_flag", None)
        if self._is_taken or flag is None or service.live is None:
            return

        with service._lock:
            if service._stopped.is_set() or service._restart_revision is not None:
                return

            self._is_taken = True
            service._restart_revision = flag.revision()
