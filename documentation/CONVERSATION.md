# Live conversation

Freefall can hold a spoken conversation with a live model instead of running the one-command loop.
The model hears the microphone continuously, calls tools to act on the Mac, and speaks back. It is
off by default.

## Start a conversation

1. In **Settings > Providers**, save a Gemini or OpenAI API key. A saved key can be reused
   even if another account is selected for planning.
2. Turn on Freefall, allow microphone access and open **Settings > Live conversation**.
3. Choose **Gemini Live** or **OpenAI Realtime**. During the session, speak without holding a key.
   The provider receives audio continuously and can receive pictures of the front window as it changes.
4. Choose **Off** to return to your usual activation method.

If the session fails, follow the notice and click **Retry**. The highlighted card shows the saved
choice. Freefall uses the regular command loop while the failure notice is visible.

## Settings

- `conversation` chooses the backend: `off` (the default), `gemini` or `openai`. It is saved with
  the other preferences and sent over the protocol as the `conversation` setting.
- `speak_replies` (default on) is the person's choice to hear replies out loud. It is sent as the
  `speak_replies` setting.
- `look_always` (default on) is the person's choice to send the window in front to the live model;
  the picture is gated by the same change gate and encoder as the planner's pictures
  (`runtime/frames/`).
- The backend's key is stored in the login keychain (`GEMINI_API_KEY` or `OPENAI_API_KEY`), the
  same way as any other account.

## How it runs

When the saved `conversation` setting names a backend, its key is stored, and the microphone is
allowed, the service starts the conversation instead of the command loop (`runtime/realtime/`,
`runtime/service.py`). The runner opens the microphone, forwards audio to the backend, steps the
agent on every event, and ends on a stop, a closed or failed backend, or a lost microphone. When it
ends, the reply still queued is silenced and the output device is released. Each
refusal (no key, no microphone, no device, could not open) is kept as a warning and the command
loop runs instead.

## Failure and retry

A refused start or a failure that ends a live conversation, such as a session the provider closes,
never turns the selected provider off.
The core keeps `conversation` as saved, shows the warning once, falls back to the command loop,
and sends a settings record with the optional `conversation_failed: true` field for the provider
that is selected. The flag appears only in `settings` and `ready` output during a failure.
Freefall never saves it. A failure that names a provider that
is no longer selected is stale and is ignored. A successful start is reported only after the
microphone is open.

To retry, the client sends `settings_set` with the same `conversation` value. That
request restarts the listener and clears the flag. Changing to another provider or `off` also
clears it, and a successful start (including a manual stop and start) clears it as well. The core
never retries a failed conversation on its own.

## The agent and its tools

The live model is given six tools (`data/prompts/realtime.yaml`):

| Tool | What it does |
| --- | --- |
| `act` | Run action lines through the same executor and safety rules as a spoken command. |
| `find` | Turn a described target into a reference (`@t1`) that `act` accepts while the screen is unchanged. |
| `check` | Ask a yes or no question about the current screen, answered by the routed cloud judge. |
| `say` | Show a short line to the person. |
| `mark` | Draw, note or erase on the overlay without acting; only those three annotation lines are accepted. |
| `task` | Hand long work to the cloud planner on a worker thread: `delegate`, `status` or `stop`. |

The instructions are in `data/prompts/realtime.txt`. The resolver
(`runtime/realtime/resolver.py`) finds a described control in the accessibility tree; role words
come from each pack's `realtime.roles` block. It does not search a picture, so a control the tree
does not list is not found. A reference expires as soon as the screen changes or an `act` or `mark`
line runs.

## Barge-in

Speech or a stop phrase interrupts the model at once: the backend's response is cancelled, the
audio output stops, the stop flag is set, and any pending tool call is answered as `interrupted`
(`runtime/realtime/bargein.py`). The runner also stops the action when the person talks over a
played reply (`runtime/realtime/runner.py`).

## Delegated tasks

The `task` tool with `delegate` hands a long request to the cloud planner on a worker thread, so the
conversation keeps listening and talking while it runs (`runtime/realtime/task.py`,
`runtime/realtime/build.py`). One actor at a time: while a task runs, `act` and `mark` are refused
as busy, and the conversation's own stop ends the task too. The task's stop never clears a double
Escape, and a task that ends reports its state (`working`, `done`, `failed` or `stopped`) without the
plan's answer text. When the planner's account, budget or connection fails, the state carries that
reason in the language of the task. A delegated task runs with the command loop's automatic turn allowance
(`runtime/longtask.py: AutomaticTurns`), and guide mode refuses delegation.

## Backends

- **Gemini Live** (`runtime/realtime/gemini.py`): model `gemini-live-1` (`data/realtime.yaml`),
  16 kHz in and 24 kHz out, over `runtime/host/gemini_socket.py`.
- **OpenAI Realtime** (`runtime/realtime/openai.py`): model `gpt-realtime` by default
  (`data/realtimeopenai.yaml`), voice `alloy`, transcription `whisper-1`, 24 kHz in and out,
  over `runtime/host/websocket.py`.

Both speak through the host `Voice` capability (`runtime/host/speech.py`): the model's own audio
goes to `audio_out`, and `runtime/speak.py` holds the policy for reading a short answer aloud
(markup stripped, at most `speech.max_chars` characters, never over the person while the
microphone is capturing), gated by `speech.enabled` and the `speak_replies` choice.

## Limits

- One `act` or `mark` call carries at most the stricter of `limits.maximum_lines_per_call`
  (12, `data/prompts/realtime.yaml`) and `chain_lines` (12, `data/fast.yaml`), shipped as 12
  lines. A call over the limit is rejected without running any line.
- A batch stops at its first fault: a malformed or unresolved line, a failed action, a stop, or a
  change into guide mode ends the call and later lines do not run. `mark` accepts only `draw`,
  `note` and `erase` lines; any other line fails the call.
- A described label must match an element's label with a similarity of at least
  `limits.minimum_label_similarity` (0.6).
- A picture of the window in front is sent whenever it changes, at most once every
  `limits.picture_minimum_gap_seconds` (1 s).
- The `check` tool gives the judge `limits.judge_timeout_seconds` (3 s).

## Safety

The conversation adds no path around the executor or `runtime/safety.py`. Every action line goes
through the same risk checks, target verification and stop guards as a spoken command, and the
stop flag it sets is the one double Escape sets. Every tool call and delegated task runs inside
the untrusted caller scope (`runtime/recall/access.py`), so the conversation cannot add, edit,
forget or clear saved facts or taught aliases.

## Not verified live

The agent, the resolver, barge-in, the runner and both backends are implemented and unit tested
with fakes only. Neither backend has been run against the live service, and the WebSocket host
capability is tested with a fake Foundation. The spoken-reply path (`runtime/speak.py`) is
implemented and unit tested, and the saved `speak_replies` choice is read on each reply, so the
spoken command loop's answers are spoken too (`runtime/announcing.py`).
