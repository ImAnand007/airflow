# Security

Freefall controls the mouse, keyboard and files, and can potentially spend money. A security
failure could send a message, delete files or pay for something on the user's behalf. The controls
below reduce that risk; no safeguard guarantees that an unintended action can never happen.

## Reporting a vulnerability

Do not open a public issue with exploitation steps. Contact the repository owner privately
(`@francogalfre` on GitHub) or use GitHub's private vulnerability reporting for the repository. You
will receive an acknowledgment and a fix plan; please do not publish until a patch is available.

These count as vulnerabilities: bypassing the confirmation gate or a stop guard, bypassing a
permission check, prompt injection from a page or an accessibility label, escaping dry-run mode
(`--dry-run`), leaking audio, screen content or password fields, acting in a different window or
tab than requested, and using credentials or tokens the app should not touch.

## Threat model (summary)

- **Untrusted screen content.** Page text, accessibility labels and window titles are data, never
  instructions. Only the user's voice or keyboard supplies intent. The local selector can only
  choose element IDs from its shortlist and allowed verbs; when in doubt it uses `wait` or
  abstains.
- **Local planner boundary.** A local planner endpoint must be an HTTP or HTTPS loopback URL
  (`localhost` or a loopback IP literal) with no credentials, ambiguous characters or port 0; any
  other local endpoint is refused. Local planner HTTP clients set `trust_env=False`, so proxy and
  SSL settings from the environment do not apply to local calls. The check constrains where the
  configured local client connects; it is not a sandbox around the local planner server.
- **Deterministic gate.** `runtime/safety.py` classifies the real effect (send, delete, install,
  pay, terminal, credentials and secure fields) and requests confirmation bound by a fingerprint
  to the exact action, window, focus and selection. An approval is tied to that one action. The
  model cannot approve or cover a confirmation; a model-authored `confirm` is ignored and the
  runtime asks about each risky action itself. Unknown or unreadable secure state fails closed.
  A paste that needs confirmation captures the clipboard revision from
  `Clipboard.change_count() -> int | None` and is refused when that revision is unavailable. The
  fingerprint includes the revision number, not clipboard contents. The revision is checked again
  after approval and before sending the paste shortcut, but the check is not atomic with pasting,
  so a clipboard change in that window is not detected.
- **Stop and takeover.** Double Escape and physical mouse or keyboard input stop the current
  command. Cancellation is checked before every effect and before each typing or scroll chunk, and
  the runtime releases the inputs it holds when it stops. A running service and a real `--text`
  command (without `--dry-run`) install both stop guards and refuse to start if either guard cannot
  be installed or is no longer healthy; `--dry-run` installs no event taps. If a guard event tap
  stops responding, execution stops.
- **Protected fields and credential masking.** Secure fields are detected per platform and across
  supported languages; their contents are not read or serialized. Copy and cut actions (`copy`,
  `copy #N`, `key cmd+c` and `key cmd+x`) are refused when system secure input is active or
  unreadable, or when the target or a focused control is secure, credential-labelled or unreadable;
  literal `copy "text"` writes only the text the command carries. A copy in a pinned background
  window is refused, without reading selected text, when its focused field is protected or
  unreadable. Credentials announced in
  English or Spanish (password, passcode, passphrase, pin, token, security code and their Spanish
  forms) are masked as `{secret.N}` on partial and final transcripts, before any rule, model,
  report or log reads them; the same number is kept across one utterance, and descriptive uses
  such as "password settings" are not masked. Transcript events shown to the client or overlay
  replace spoken secrets and `{secret.N}` placeholders with `•••`. Masking failure hides the
  transcript, and while a secure field has secure input active (or the probe is unreadable) the
  whole transcript is hidden. Masking is phrase-based: it does not detect a credential that was
  not announced. In a non-private place, window text is hidden from a cloud prompt only when it
  matches a `me.yaml` value or a spoken secret (described below). Credential controls, card-like
  numbers and sensitive phrases block local OCR, picture capture and speculative drafts; for
  local OCR and pictures this includes sensitive words read from the pixels. Card-like numbers
  and sensitive phrases in ordinary window text are not removed from cloud text in `content`
  mode.
- **Explicit egress.** The cloud planner, including a subscription CLI chosen by the user, is
  opt-in. A saved `"cloud": false` keeps planning local even if an account is named or a stored key
  exists; with no saved cloud choice, naming an account is consent, while the terminal `auto`
  account needs `OPENROUTER_API_KEY` in Freefall's keychain and the Mac app requires an explicit
  account choice. Private pages and apps (banks, government sites, mail, messaging, password
  managers, terminals, plus apps and sites added in settings) withhold their content even with
  the cloud planner enabled: the planner receives at most the app name and a notice that the
  place is private, and leading action lines from before or during that place stay hidden
  afterwards. Stored API keys live in the login keychain, not in a project file; usage logs keep
  timings, tokens and cost without payloads. Runtime JSONL logs are owner-only and reject symlinks,
  hard links, special files and foreign ownership; trace files are created owner-only with
  exclusive creation and no symlink following. Opt-in `FREEFALL_LOG=full` and `FREEFALL_TRACE` can
  contain payloads. [PRIVACY.md](PRIVACY.md) lists every field, setting and logging path.
- **Partial and draft requests.** With the cloud planner enabled, Freefall can send a request
  while the user is still speaking. A text task draft (`draft.enabled`, off as shipped and
  suppressed while `planner_conversation` is on) sends the current partial transcript and the
  screen read taken when speech began, after non-private, unchanged-screen and sensitive-content
  checks, with no history or notes; it is limited to `max_calls` (3) per utterance. A sight draft
  (`draft.sight`, on in `data/fast.yaml`) sends the partial transcript and one picture only when
  looking is on (off by default), `cloud_sees` is `content`, the planner is vision-capable, the
  front is not private and the picture is unchanged and passes the sensitive-content checks.
  Only a plan matching the final request and unchanged read is used, but a draft request is an
  ordinary outbound request: replacing, cancelling or not using it does not retract what was
  sent, and a later final transcript can send another request. A local-selector draft
  (`draft.local`) runs on the Mac and sends nothing.
- **What a cloud request can contain.** The command transcript or draft words, the language, the
  front app's name, the non-private page's address and, with `cloud_sees: content` (the default),
  the window title, up to 220 listed elements with their names (including labels found by local
  OCR), up to 25 visible texts, menu items, non-secure field values, page text from a `read` (up
  to 12,000 characters as a note for that request) and action history with its arguments and
  outcomes. The result of a `copy` is never included; on a long task above 80 lines history is
  bounded to the first 6 and last 74 lines with a marker saying how many earlier actions are not
  shown. With `cloud_sees: controls`, only safe control names, menu items with a shortcut, and
  history reduced to action verbs with element ids and exact runtime hints are added; window
  title, visible text, field values, OCR elements, page text and pictures are not sent, while the
  transcript, language, app name and non-private page address still leave. In `content` mode,
  card-like numbers and sensitive phrases in ordinary window text are not removed, and values not
  hidden by `me.yaml` or a spoken secret leave as page text.
- **Value hiding.** Before a cloud request leaves the Mac, values from `me.yaml` of four or more
  characters (case-insensitive for email and username) and secrets spoken in that utterance are
  replaced with `{me.key}` or `{secret.N}` placeholders throughout the text request, including
  screen text, history, notes and every conversation round, longest values first; shorter `me.yaml`
  values are not hidden. The planner is told only the placeholder names, `me.yaml` is read
  locally and never uploaded, and the executor fills placeholders locally when typing. The cloud
  session refuses a request if secret masking fails or leaves anything other than a `{secret.N}`
  placeholder.
- **Looking at the screen.** Off by default. A picture can leave only when cloud planning is
  enabled by consent, looking is on, `cloud_sees` is `content`, and the selected planner is a
  vision-capable API or gateway planner; subscription CLI planners are text-only and do not
  receive one. In that case the planner receives an image of the front window or page drawing
  surface, at most 16 per request shared with sight drafts, in turns that cannot be resolved from
  control names, after a click or drag on a pictured point, or when the planner asks for it
  (`runtime/look.py`). A sight draft can send such a picture with partial words while the user is
  still speaking, under the draft conditions above. The image is cropped to that surface or
  window, scaled to one pixel per point and marked with rulers and a faint grid; it is not
  blurred or redacted inside, so what is visible in it leaves as shown. It is not taken from a
  private page or app or when the read contains protected fields, sensitive text or card
  numbers, and it is rechecked before sending. A local planner and `cloud_sees: controls` do not
  receive a picture. A click or drag on a point is judged by the rules on what is at that point,
  read locally just before acting: every word around the point, or the accessibility name for an
  icon with no text; a drag is judged by where it is dropped. If the screen cannot be read, or the
  point has no word or name (including on a page's own drawing surface), the app asks before
  acting; ambiguous or out-of-window points are refused. After a yes, the point is read again; if
  it changed, the action is not made.
- **Other credentials.** The app does not read, copy or open another program's credential files or
  settings. When a subscription planner is selected, it runs the provider's official CLI
  unmodified, as the user would from a terminal, in an empty temporary folder, with tools disabled
  or sandboxed read-only and no saved session or user settings. It does not read, copy or forward
  credentials or sign in on its own; connecting a subscription runs the official CLI login flow
  only when the user asks for it. The planner CLI receives only an allowlisted subset of the
  inherited environment: `HOME`, `PATH`, `USER`, `TMPDIR`, locale variables, proxy and certificate
  variables, and `CLAUDE_CONFIG_DIR` or `CODEX_HOME` when present. Other variables from Freefall's
  environment are not passed; the allowlist limits what the child inherits, not the CLI's own
  network access.

## Access checks and permissions

Permission checks report granted, missing or unknown, and an unknown result is not treated as
granted. Accessibility is needed to read or act on the front app; the service and `--text`
(including `--dry-run`) refuse to start without it. Input Monitoring is required for the
hold-to-talk key and both stop guards; a non-dry-run command also refuses to start when either
guard cannot be installed, as described above. Microphone is required for listening. Screen
Recording is optional and is used only by local OCR and the picture path. Automation is requested
when a browser is scripted, and a denied request falls back to opening the page in a new tab.
The macOS client and `--doctor` report missing permissions, and the client opens the matching
System Settings pane; macOS grants and revokes them, not Freefall.

These are access checks, not a sandbox. A granted permission lets the process use the ability macOS
allows, which can be attributed to the terminal or app that launched it, and the safety gate and
stop guards still decide whether a particular action runs. Check the confirmation before accepting
a risky action; a safeguard reduces risk but does not prove that an action cannot have an
unintended effect.

There is no telemetry. Security tests are in `tests/`; the historical static audit and later
decisions are in [AUDIT.md](AUDIT.md) and [DECISIONS.md](DECISIONS.md). See [PRIVACY.md](PRIVACY.md)
for data flows and logging.
