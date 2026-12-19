# Security

Freefall controls the mouse, keyboard and files, and can potentially spend money. A security
failure could send a message, delete files or pay for something on the user's behalf.

## Reporting a vulnerability

Do not open a public issue with exploitation steps. Contact the repository owner privately
(`@francogalfre` on GitHub) or use GitHub's private vulnerability reporting for the repository. You
will receive an acknowledgment and a fix plan; please do not publish until a patch is available.

These count as vulnerabilities: bypassing the confirmation gate, prompt injection from a page or
an accessibility label, escaping dry-run mode (`--dry-run`), leaking audio, screen content or
password fields, acting in a different window or tab than requested, and using credentials or
tokens the app should not touch.

## Threat model (summary)

- **Untrusted screen content.** Page text, AX/UIA/AT-SPI labels and window titles are data, never
  instructions. Only the user's voice or keyboard supplies intent. The local selector can only
  choose element IDs from its shortlist and allowed verbs; when in doubt it uses `wait` or
  abstains.
- **Deterministic gate.** `runtime/safety.py` classifies the real effect (send, delete, install,
  pay, terminal, credentials and secure fields) and requests confirmation bound by a fingerprint
  to the exact action, window, focus and selection. An approval never covers another action. The
  model cannot approve or cover a confirmation; a model-authored `confirm` is ignored and the
  runtime asks about each risky action itself. Unknown or unreadable secure state fails closed.
- **Stop and takeover.** Double Escape and physical mouse or keyboard input from the user halt the
  entire command. Cancellation is checked before every effect and every typing or scroll chunk. If
  a guard event tap cannot be installed or stops responding, execution stops.
- **Protected fields.** Secure fields are detected per platform and across supported languages;
  their contents are never read or serialized. Passwords said aloud are masked before they reach
  any rule, model, report or log. Credential controls, card-like numbers and sensitive phrases
  (including text read from pixels) block local OCR and screen capture for looking; card-like
  numbers and sensitive phrases in ordinary window text are not filtered out of cloud text in
  `content` mode.
- **Explicit egress.** The cloud planner, including a subscription CLI chosen by the user, is
  opt-in. A saved `"cloud": false` keeps planning local even if an account is named or a stored key
  exists; with no saved cloud choice, naming an account is consent, while the terminal `auto`
  account needs `OPENROUTER_API_KEY` in Freefall's keychain and the Mac app requires an explicit
  account choice. When enabled, a request can contain the command transcript, language, front app
  name, action history and, depending on `cloud_sees`, the non-private window's title, address,
  controls, visible text and non-secure field values. Action history is sent in full for ordinary
  requests in `content` mode, except that a `copy` result is never included; on a long task above
  80 lines it is bounded to the first 6 and last 74 lines with a marker saying how many earlier
  actions are not shown. In `controls` mode history is reduced to action verbs with element ids
  and exact runtime hints, without arguments or outcomes, and no window title, visible text, field
  values, OCR elements or picture is sent. Values from `me.yaml` of four or more characters
  (case-insensitive for email and username) and passwords spoken in the request are replaced with
  placeholders before leaving the Mac; shorter `me.yaml` values are not hidden. Private pages and
  apps (banks, government sites, mail, messaging, password managers, terminals) withhold their
  content even with the cloud planner enabled: the planner receives at most the app name and a
  notice that the place is private, and leading action lines from before or during that place
  stay hidden afterwards. Stored API keys live in the login keychain, never in a project file;
  usage logs keep timings, tokens and cost without payloads. [PRIVACY.md](PRIVACY.md) lists every
  field and setting.
- **Looking at the screen.** Off by default. A picture can leave only when cloud planning is
  enabled by consent, looking is on, `cloud_sees` is `content`, and the selected planner is a
  vision-capable API or gateway planner (`key`, `gemini`, or `vercel`); subscription CLI planners
  (`claude` and `chatgpt`) are text-only and never receive one. In that case the planner receives
  an image of the front window or page drawing surface, at most 16 per request, in turns that
  cannot be resolved from control names, after a click or drag on a pictured point, or when the
  planner asks for it (`runtime/look.py`). The image is cropped to that surface or window, scaled
  to one pixel per point and marked with rulers and a faint grid; it is not blurred or redacted
  inside, so what is visible in it leaves as shown. It is never taken from a private page or app
  or when the read contains protected fields, sensitive text or card numbers, and it is rechecked
  before sending. A local planner and `cloud_sees: controls` never receive a picture. A click or
  drag on a point is judged by the rules on what is at that point, read locally just before
  acting: every word around the point, or the accessibility name for an icon with no text; a drag
  is judged by where it is dropped. If the screen cannot be read, or the point has no word or name
  (including on a page's own drawing surface), the app asks before acting; ambiguous or
  out-of-window points are refused. After a yes, the point is read again; if it changed, the
  action is not made.
- **Other credentials.** The app never reads, copies or opens another program's credential files or
  settings. When a subscription planner is selected, it runs the provider's official CLI
  unmodified, as the user would from a terminal, in an empty temporary folder, with tools disabled
  or sandboxed read-only and no saved session or user settings. It never reads, copies or forwards
  credentials or signs in on its own; connecting a subscription runs the official CLI login flow
  only when the user asks for it.

## Current scope

Freefall requires four macOS permissions: Accessibility, Input Monitoring, Microphone and Screen
Recording. There is no telemetry. Security tests and known bugs are listed in [AUDIT.md](AUDIT.md);
see [PRIVACY.md](PRIVACY.md) for data flows and logging.
