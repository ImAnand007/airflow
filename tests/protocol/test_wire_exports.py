from runtime import wire, wiretypes

REEXPORTED_NAMES = (
    "PROTOCOL_VERSION", "MAX_RECORD_BYTES", "STATES", "RISKS", "CLOSE_REASONS",
    "PERMISSION_STATES", "ACTIVATION_MODES", "CLOUD_VALUES", "ACCOUNT_VALUES",
    "OVERLAY_OPS", "DRAW_SHAPES", "SETTINGS_FIELDS", "PRIVACY_KINDS", "WireError",
    "Settings", "Accounts", "Changes", "Hello", "Start", "Stop", "Cancel", "Say",
    "SettingsSet", "ConfirmReply", "PermissionsCheck", "Quit", "PrivacyAdd",
    "PrivacyRemove", "HistoryClear", "ProfileReload", "Ready", "Background", "State",
    "Transcript", "Action", "Answer", "ConfirmRequest", "ConfirmClosed", "Overlay",
    "Download", "Permissions", "SettingsChanged", "Warning", "Error", "Bye",
    "HistoryCleared", "Level", "Looked",
)


def test_wire_reexports_the_types_and_constants_from_wiretypes() -> None:
    for name in REEXPORTED_NAMES:
        assert getattr(wire, name) is getattr(wiretypes, name)
