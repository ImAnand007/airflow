import plistlib

ENTITLEMENT_KEYS = (
    "com.apple.security.device.audio-input",
    "com.apple.security.automation.apple-events",
    "com.apple.security.cs.disable-library-validation",
    "com.apple.security.cs.allow-jit",
    "com.apple.security.cs.allow-unsigned-executable-memory",
)
ENTITLEMENTS_XML = plistlib.dumps(dict.fromkeys(ENTITLEMENT_KEYS, True)).decode()
