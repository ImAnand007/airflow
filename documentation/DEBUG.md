# Debug log reader

`tools.debug` is a local, opt-in command line reader for Airflow's JSONL logs. It prints
compact JSON rows to stdout, one flushed line at a time, and status messages to stderr.

```sh
.venv/bin/python -m tools.debug
.venv/bin/python -m tools.debug --last 25
.venv/bin/python -m tools.debug --last 0
.venv/bin/python -m tools.debug --logs "/path/to/logs"
.venv/bin/python -m tools.debug --follow
.venv/bin/python -m tools.debug --follow --seconds 30
.venv/bin/python -m tools.debug --live --seconds 30
```

`--last N` shows the most recent rows chronologically across `session.jsonl`,
`decisions.jsonl`, `usage.jsonl` and `debug.jsonl` (default 10, 0 is allowed, maximum 10000).
It applies only to the snapshot view and is ignored with `--follow` or `--live`.
`--follow` starts at the current end of those files and streams appended completed rows until
Ctrl+C or an optional positive `--seconds` duration (maximum 3600). It handles absent files,
partial writes, rotation, truncation and unsafe links or special files without rereading whole
files on every tick. Existing installations work read-only with the logs they already have.
Deeper per-command runtime events are optional and appear only when the runtime writes
`debug.jsonl`; older installations only have logs completed by their version.

What broke inside Airflow and was gone on from is in `failures.jsonl` of the same folder, one row each, which this reader
does not show: open it to see the kind of the error and the lines of code it came through. `python -m runtime --doctor`
tells the last one.

`--live` implies `--follow` and also owns an empty, owner-only `debug.active` marker (`0600`)
in the logs directory. Its modification time is refreshed about every 3 seconds and expires
after 10 seconds without a heartbeat. A fresh marker refuses a concurrent live session; a
stale marker is recovered only when it is an empty, owner-only regular file with a single link,
otherwise the command fails closed without modifying it. On POSIX, the logs directory must not
be group or other writable. The marker is removed on normal exit, Ctrl+C or error, and no other
file in the logs directory is written.

Privacy and limits: everything stays local, with no network calls, telemetry or automatic
upload. Only the four fixed log names and the optional `debug.active` marker are read; raw log
content and exceptions are never echoed. Log records and JSON parsing are bounded (256 KiB per
record), and follow uses bounded memory. Output assumes the shared summary projector returns
safe rows; invalid or oversized input is skipped. `--follow` without `--live` is read-only; the
only write is the `debug.active` marker. Stop any mode with Ctrl+C.
