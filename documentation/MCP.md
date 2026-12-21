# Driving Freefall from another agent (MCP)

Freefall can be served over the Model Context Protocol so another agent, such as a coding agent,
can observe this Mac, start a task written in text, send action lines and stop, all on the same
executor and the same local safety rules a spoken command uses.

The server speaks JSON-RPC 2.0 over newline-delimited JSON on standard input and output
(`python -m runtime.mcp`). On macOS it is the only transport today; the tools themselves are
portable and run behind the `runtime.host` protocols.

## Register it in a client

Point the client at the interpreter in the checkout and the module. Without `--live` actions do
not run: the server starts in `dry-run`, so every action is checked against the local rules but
not carried out.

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

Useful options: `--live` lets the tools act, `--lang <code>` fixes the language pack in
`data/lang` (default `auto`), and `--brain mlx|openrouter|local` chooses the planner.

With `--live` the initial mode is `act`. Without it, `freefall_set_mode` cannot make actions run:
the service stays in dry-run. Reading and acting need the macOS Accessibility permission, and a
picture also needs Screen Recording.

## Tools

- `freefall_observe` (optional `include_picture`, default `false`): the app in front, its window
  title and the accessibility elements with their ids. With `include_picture: true` it adds a
  JPEG image content block after the text when looking is enabled and the capture passes its
  checks. If the picture is withheld, the result still has only the text block.
- `freefall_run_task` (`text`, optional `language`): starts a task the way a spoken one starts
  and returns its id at once.
- `freefall_task_status` (`id`): one task, whether it is running and its short result once it has
  ended.
- `freefall_tasks`: every task the server knows, oldest first.
- `freefall_act` (`lines`, optional `language`, optional `observe_after`, optional
  `include_picture`): action lines, exactly as a planner writes them, one per entry. See
  [Action batches](#action-batches).
- `freefall_judge` (`question`, optional `language`): a yes or no question about the screen,
  answered in one or two sentences.
- `freefall_stop`: stops what is running now. It is answered while a task still runs, so it can
  interrupt one. See [Targets and cancellation](#targets-and-cancellation).
- `freefall_set_mode` (`mode`): `act` runs actions, `guide` only describes what would happen,
  `dry-run` checks them against the safety rules without acting.

An unknown method gets `-32601`, malformed parameters `-32602`, a line that is not JSON `-32700`
and a message over one mebibyte `-32700`. A tool that fails answers with `isError: true` and the
reason in its text, so the agent can correct itself.

## Action batches

`freefall_act` takes a non-empty `lines` array of strings. A batch runs at most `chain_lines`
entries (`12` in the shipped `data/fast.yaml`); a longer batch is rejected with `-32602` before
any action runs. Empty arrays, non-string entries and unknown arguments are also rejected before
acting. Every entry goes through the same executor and local risk checks as a spoken command.

Without `observe_after` (the default), the result has one text block with one line per action
outcome. Freefall stops at the first invalid line or unsuccessful action and reports outcomes
through that step with `isError: true`; earlier actions remain in effect. A line returning
`guide` or `dry_run` counts as successful, so the batch continues.

With `observe_after: true`, a successful batch returns the screen after it, as `freefall_observe`
does: first the action outcome text block, then the observation text block. With
`include_picture: true` it also returns the same JPEG image block when a picture is allowed.
`include_picture` is accepted only together with `observe_after: true`; sending it with
`observe_after` omitted or `false` is invalid, even when `include_picture` is `false`.

A batch that fails on a malformed line or an unsuccessful action never observes and returns no
picture. If the observation itself fails after a successful batch, the action outcomes are
returned with `isError: true`,
`observe failed: <error type>` appended and no picture, without repeating any action.

## Targets and cancellation

Each observation (`freefall_observe`, or the post-batch observation with `observe_after: true`)
remembers the screen it returned. Before each `freefall_act` line, the server reads the screen
fresh and checks the line against that target:

- A line naming element ids (`#N`) is rejected as `stale` before dispatch when the element changed
  since the last observation: same exact process, window, document and control. A drag checks
  both ids. In live mode, a line naming element ids before any observation is rejected as `stale`
  until the first observation; without `--live` or in `dry-run`, it still runs.
- A line naming no element id is checked against the previous successful line in the same batch.
  The fresh screen must still be the place that line reached: the same app for a key or other
  action, the opened app for `open_app`, and the requested site on a new document for `open_url`
  with `tab`. Otherwise the line is rejected before dispatch as `stale` because the destination
  changed before the next action.

A post-batch observation replaces the remembered screen. Changing mode with
`freefall_set_mode` or running a task clears it. Without `observe_after`, the previous reference
remains, so a later line on a changed screen can fail as stale.

`freefall_stop` sets the same stop flag as the double-Escape key and the takeover watcher, and
answers `stopped` at once on the input thread without waiting for the batch or task lock. It can
interrupt a running task or judge, and it sets the stop flag the executor checks during a batch.
A task scheduled before the stop that is still waiting for the lock or is starting does not start
or finish, and its recorded status becomes `stopped`. Starting a new task after an earlier stop
clears that older stop when the task begins; a newer stop, including a repeated double Escape, is
never cleared by an older queued task.

`freefall_act` holds one lock for the whole batch and its post-batch observation. Observing, tasks
and judging also serialize on that lock and do not interleave with a batch. `freefall_stop` and
`ping` are answered without waiting for it.

## Example

Formatted over several lines for reading; each message is one newline-terminated line on the
wire. A `freefall_act` call with `observe_after` and `include_picture`:

```json
{
  "jsonrpc": "2.0",
  "id": 4,
  "method": "tools/call",
  "params": {
    "name": "freefall_act",
    "arguments": {
      "lines": ["press #1"],
      "observe_after": true,
      "include_picture": true
    }
  }
}
```

For a successful batch where the picture is allowed, the result has this exact shape:

```json
{
  "jsonrpc": "2.0",
  "id": 4,
  "result": {
    "content": [
      {"type": "text", "text": "done press #1"},
      {"type": "text", "text": "<observed screen text>"},
      {"type": "image", "data": "<base64 JPEG>", "mimeType": "image/jpeg"}
    ],
    "isError": false
  }
}
```

Without `observe_after`, the result has only the first text block. Without a picture the image
block is omitted. On failure, the result has only a text block with `isError: true` and does not
observe.

## Safety

The server adds no path around the executor or `runtime/safety.py`. Sending, deleting, paying,
typing into password fields and terminals are still decided locally: a model, and the agent
driving this server, cannot change that policy. `freefall_act` lines go through the same risk
checks, target verification and stop guards as a spoken command. `freefall_set_mode` selects how
the tools behave, never whether the local safety rules apply, and without `--live` actions stay
in dry-run.

`freefall_observe` and `freefall_act` with `observe_after` release a picture only when it was
requested, looking is enabled for the user, and the exact process, window and document still
match right before the image leaves. Looking ships enabled (`data/fast.yaml: look.enabled: true`).
The shipped setting `look.strict: false` suspends the private app and site check, the sensitive
content check and the pixel text check; `look.strict: true` restores them. The identity checks
and the recheck before sending run in both modes. A picture that does not pass is omitted.

Nothing the agent sends is written anywhere; the server keeps only the short result of each task
in memory, bounded to the most recent hundred.

A task, a judge call or a mode change invalidates a prior observation. Observe again before
using element ids. Point actions require a fresh pixel check that the server cannot perform,
so the server refuses those actions as stale.
