# Driving Freefall from another agent (MCP)

Freefall can be served over the Model Context Protocol so another agent, such as a coding agent,
can observe this Mac, start a task written in text, send action lines and stop, all on the same
executor and the same local safety rules a spoken command uses.

The server speaks JSON-RPC 2.0 over newline-delimited JSON on standard input and output
(`python -m runtime.mcp`). On macOS it is the only transport today; the tools themselves are
portable and run behind the `runtime.host` protocols.

## Register it in a client

Point the client at the interpreter in the checkout and the module. Without `--live` the server
only observes: it builds the agent but every action is checked and not carried out.

```json
{
  "mcpServers": {
    "freefall": {
      "command": "/path/to/freefall/.venv/bin/python",
      "args": ["-m", "runtime.mcp", "--live"],
      "cwd": "/path/to/freefall"
    }
  }
}
```

Useful options: `--live` lets the tools act, `--lang <code>` fixes the language a pack in
`data/lang` (default `auto`), and `--brain mlx|openrouter|local` chooses the planner.

## Tools

- `freefall_observe` (optional `include_picture`): the app in front, its window title and the
  accessibility elements with their ids. With `include_picture` it also returns a JPEG image
  content block, when looking is on.
- `freefall_run_task` (`text`, optional `language`): starts a task the way a spoken one starts and
  returns its id at once.
- `freefall_task_status` (`id`): one task, whether it is running and its short result once it has
  ended.
- `freefall_tasks`: every task the server knows, oldest first.
- `freefall_act` (`lines`, optional `language`, optional `observe_after`, optional
  `include_picture`): action lines, exactly as a planner writes them, one per entry. Freefall
  stops at the first invalid line or unsuccessful action and reports results through that step.
  Earlier actions remain in effect. A batch runs at most `chain_lines` lines from
  `data/fast.yaml`; a longer batch is rejected before any action runs. With `observe_after: true`
  a successful batch returns the screen after it, as `freefall_observe` does, followed by the
  same text block and, with `include_picture: true`, the same image block. `include_picture` is
  accepted only together with `observe_after: true`. An unsuccessful batch never observes, and a
  failed observation returns the action results with `isError: true` and no picture, without
  repeating any action.
- `freefall_judge` (`question`, optional `language`): a yes or no question about the screen,
  answered in one or two sentences.
- `freefall_stop`: stops the task that is running now. It is answered while the task still runs, so
  it can interrupt one.
- `freefall_set_mode` (`mode`): `act` runs actions, `guide` only describes what would happen,
  `dry-run` checks them against the safety rules without acting.

An unknown method gets `-32601`, malformed parameters `-32602`, a line that is not JSON `-32700`
and a message over one mebibyte `-32700`. A tool that fails answers with `isError: true` and the
reason in its text, so the agent can correct itself.

## Safety

The server adds no path around the executor or `runtime/safety.py`. Sending, deleting, paying,
typing into password fields and terminals are still decided locally: a model, and the agent driving
this server, cannot change that policy, and `freefall_act` lines go through the same risk checks,
target verification and stop guards as a spoken command. `freefall_stop` sets the same stop flag
the double-Escape key and the takeover watcher set, so a running task ends the way it always does.
Each action batch and its `observe_after` observation run under one lock shared with tasks, so
they never interleave with one; `freefall_stop` does not wait for that lock. A picture is released
by `freefall_observe` and by `freefall_act` with `observe_after` only while looking is consented
and after the exact process, window and document are checked again right before the image leaves.
Lines that name an element id (including `press #N`, `type #N` and `drag #N #M`) need the screen
from a fresh `freefall_observe`: a task, a judge call or a mode change clears that reference, and
the lines are rejected as stale until the next observation. Point lines (`press #N x y`,
`open #N x y`, `menu #N x y`, `drag #N x1 y1 x2 y2`) need a fresh pixel check that this server
does not perform, so they are always refused as stale with the detail `a point line needs a fresh
pixel check, which this server does not perform`.
Nothing the agent sends is written anywhere; the server keeps only the short result of each task in
memory, bounded to the most recent hundred.
