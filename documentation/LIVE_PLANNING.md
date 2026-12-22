# Gemini Live 1 text planning

Gemini Live 1 text planning is an experimental option in Freefall. It is off by default.
When enabled, Freefall uses Gemini Live 1 with discrete text turns for cloud planning.

## Enable

1. Open **Settings > Providers** and select **Gemini**.
2. Quit the app and write this in `~/Library/Application Support/Freefall/intelligence.json`. The
   settings window has no switch for the option.

   ```json
   {
     "primary": "gemini",
     "fallback": "none",
     "profile": "balanced",
     "model": "",
     "limit_cents": 0,
     "alert_percent": 80,
     "gemini_live": true
   }
   ```

Use a direct Gemini API key. The model must be set to **Automatic**, and no fallback account may
be selected. The option is incompatible with a nonzero monthly budget. Leave it off if you rely on
the monthly budget to cap spending.

## Data flow

- Freefall sends only the command and window text that the normal planner is already permitted to
  send, with the same redaction applied.
- Text travels over the Gemini Live Interactions WebSocket with `store` false.
- The session exposes one function, `propose_action`.
- Freefall verifies each proposed action locally before execution.
- The observation goes back through `function_result` over the same command socket.
- Incoming transcripts and audio are ignored.
- Freefall does not transmit voice or video with this option.
- The option does not retry requests, share images, or use drafts.

## Protocol note

Gemini Live 1 accepts discrete text turns during a session. Gemini Live Duplex 1 is designed
for continuous media and cannot accept discrete text turns mid-session. Provider charges can
apply. Freefall leaves unknown costs blank. Disabling storage in the request does not guarantee
zero retention by the provider.

See the [official Gemini Live Interactions documentation](https://aistudio.google.com/docs/live-api/live-interactions).
