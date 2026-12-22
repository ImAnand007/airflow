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
  ended: `done`, `stopped`, or `failed` when it ended with an error, a refusal or a last action
  that did not happen, with the reason. A planner that finished the task after an action failed
  or went stale leaves it `done`.
- `freefall_tasks`: every task the server knows, oldest first.
- `freefall_act` (`lines`, optional `language`, optional `observe_after`, optional
  `include_picture`): action lines, exactly as a planner writes them, one per entry. See
  [Action batches](#action-batches).
- `freefall_judge` (`question`, optional `language`): a yes or no question about the screen,
  answered in one or two sentences.
- `freefall_stop`: stops what is running now. It is answered while a task still runs, so it can
  interrupt one. Unknown named arguments are ignored so a stop still reaches the task. See
  [Targets and cancellation](#targets-and-cancellation).
- `freefall_set_mode` (`mode`): `act` runs actions, `guide` only describes what would happen,
  `dry-run` checks them against the safety rules without acting.

`language` is `auto` or the code of a pack in `data/lang`; any other value is rejected with
`-32602`. Without it, or with `auto`, a task or a question is read in the language it is written in,
unless `--lang` fixed one.

An unknown method gets `-32601`, malformed parameters `-32602`, a line that is not UTF-8 or not JSON
or that is nested too deeply `-32700`, a message that is not a valid JSON-RPC request `-32600` and a
message over one mebibyte `-32700`. An action that fails, a malformed line and an unknown task
answer with `isError: true` and the reason in its text, so the agent can correct itself; an
unexpected handler error answers with `-32603`. When Freefall cannot start, because a permission, a
guard or the local model is missing, the error says which one.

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
remembers the screen it returned. In `act` and `dry-run` modes, before each `freefall_act` line
the server reads the screen fresh and checks the line against that target. In `guide` mode it
reads no screen, checks nothing and reports every line as `guide`. The checks are:

- A line naming element ids (`#N`) is rejected as `stale` before dispatch when the element changed
  since the last observation: same exact process, window, document and control. A drag checks
  both ids. With live execution, observe the screen before the first element action. A dry run
  can start without a prior observation. Point actions such as `press #N x y` need a
  fresh pixel check that this server does not perform, so they are always refused as `stale`
  with detail `a point line needs a fresh pixel check, which this server does not perform`,
  before or after an observation.
- A line naming no element id is checked against the previous successful acting line in the same
  batch, when there is one. The fresh screen must still be the place that line reached: the same
  app for a key or other action, the opened app for `open_app`, and the requested site on a new
  document for `open_url` with `tab`. Otherwise the line is rejected before dispatch as `stale`
  because the destination changed before the next action. A line that changes nothing (`wait`,
  `answer`, `done`, a `noop`, or any line in `guide` or `dry-run`) does not replace that previous
  step.

A post-batch observation replaces the remembered screen. A failed observation, a stop, a mode
change (even to the same mode), a task or a judge call clears it. Element ids remain stale
until the next observation. `freefall_run_task` returns before its task takes the lock, so the
task clears the observation once it begins. Without `observe_after`, the remembered observation
remains and earlier actions do not refresh it, so a later element line on a changed screen can
fail as stale.

`freefall_stop` sets the same stop flag as the double-Escape key and the takeover watcher, and
answers `stopped` at once on the input thread without waiting for the batch or task lock. It can
interrupt a running task or judge, and it sets the stop flag the executor checks during a batch.
A task or a judge that arrived before the stop and is still waiting, behind a long batch for
instance, never starts: the task records status `stopped` and the judge answers with empty text. A
task already starting does not finish and is `stopped` too. Starting a new task after an earlier stop
clears that older stop when the task begins; a newer stop, including a repeated double Escape, is
never cleared by a task that arrived before it.

A `freefall_act` that arrives after `freefall_stop` clears that stop and runs; one that was already
waiting when the stop arrived does not run. A stop the person raised, by double Escape or by taking
over, is never cleared by `freefall_act`: it answers `stopped` until a new task begins.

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
The shipped setting `look.strict: false` skips the sensitive content and pixel text checks.
Setting `look.strict: true` restores both checks. The identity checks
and the recheck before sending run in both modes. A picture that does not pass is omitted.

MCP callers run untrusted: requests through the server cannot add, edit, forget or clear saved
facts or taught aliases.

Nothing the agent sends is written anywhere; the server keeps only the short result of each task
in memory, bounded to the most recent hundred.
