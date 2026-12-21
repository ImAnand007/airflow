from __future__ import annotations

from enum import StrEnum


class FocusRefusal(StrEnum):
    STOPPED = "stopped"
    INPUT_UNCERTAIN = "input_uncertain"
    THIRD_APP = "third_app"
    USER_TAKEOVER = "user_takeover"
    FOCUS_LOST = "focus_lost"
    EXPIRED = "expired"
    TARGET_CLOSED = "target_closed"
    MODAL_CHANGE = "modal_change"
    WINDOW_CHANGED = "window_changed"
    NO_WINDOW_PROOF = "no_window_proof"
    NO_HANDBACK = "no_handback"
    ACTIVATION_FAILED = "activation_failed"
    CLOSED = "closed"
