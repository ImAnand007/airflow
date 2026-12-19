DIRECTORY_MODE = 0o700
FILE_MODE = 0o600
CONNECTION_TIMEOUT_IN_SECONDS = 5.0
PREFERENCES_ROW_ID = 1
BEGIN_IMMEDIATE = "BEGIN IMMEDIATE"

CREATE_EVENTS_TABLE = """
CREATE TABLE IF NOT EXISTS events (
    at REAL NOT NULL,
    kind TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    duration_ms REAL,
    first_ms REAL,
    input_tokens INTEGER,
    output_tokens INTEGER,
    cached_tokens INTEGER,
    reasoning_tokens INTEGER,
    cost_usd REAL,
    images INTEGER NOT NULL,
    actions INTEGER NOT NULL,
    audio_seconds REAL,
    outcome TEXT NOT NULL,
    first_line_ms REAL
)
"""

ADD_EVENTS_FIRST_LINE_COLUMN = """
ALTER TABLE events ADD COLUMN first_line_ms REAL
"""

EVENTS_COLUMNS = """
PRAGMA table_info(events)
"""

CREATE_EVENTS_TIME_INDEX = """
CREATE INDEX IF NOT EXISTS events_at_index ON events (at)
"""

CREATE_PREFERENCES_TABLE = """
CREATE TABLE IF NOT EXISTS preferences (
    id INTEGER PRIMARY KEY,
    enabled INTEGER NOT NULL
)
"""

INSERT_EVENT = """
INSERT INTO events (
    at, kind, provider, model, duration_ms, first_ms,
    input_tokens, output_tokens, cached_tokens, reasoning_tokens,
    cost_usd, images, actions, audio_seconds, outcome, first_line_ms
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

UPSERT_PREFERENCE = """
INSERT INTO preferences (id, enabled) VALUES (?, ?)
ON CONFLICT(id) DO UPDATE SET enabled = excluded.enabled
"""

MONTH_COST = """
SELECT SUM(cost_usd) FROM events
WHERE at >= ? AND at < ? AND cost_usd IS NOT NULL
"""
