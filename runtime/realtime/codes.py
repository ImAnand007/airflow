from __future__ import annotations

LIVE_KEY = "live.key"
LIVE_PERMISSION = "live.permission"
LIVE_DEVICE = "live.device"
LIVE_CONNECTION = "live.connection"
LIVE_TIMEOUT = "live.timeout"
LIVE_AUTH = "live.auth"
LIVE_QUOTA = "live.quota"
LIVE_SETUP = "live.setup"
ALL_CODES = frozenset((
    LIVE_KEY, LIVE_PERMISSION, LIVE_DEVICE, LIVE_CONNECTION,
    LIVE_TIMEOUT, LIVE_AUTH, LIVE_QUOTA, LIVE_SETUP,
))
