# Security

Airflow controls the mouse, keyboard and files, and can potentially spend money. A security
failure could send a message, delete files or pay for something on the user's behalf. The controls
below reduce that risk; no safeguard guarantees that an unintended action can never happen.

## Reporting a vulnerability

Do not open a public issue with exploitation steps. Contact the repository owner privately
(`@francogalfre` on GitHub) or use GitHub's private vulnerability reporting for the repository. You
will receive an acknowledgment and a fix plan; please do not publish until a patch is available.

These count as vulnerabilities: overriding the configured execution policy or a stop guard, bypassing a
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
- **Execution policy.** The app and CLI run directly by default. Sending, deleting, paying,
  installing, using credentials and entering terminal commands can take effect immediately.
  A mistaken transcript or plan can cause irreversible changes. The CLI offers `--confirm dialog`
  to ask for each classified risk and `--confirm deny` to refuse it. The executor ignores
  model-authored `confirm` actions. Local rules in `runtime/safety.py` classify effects in all modes.
  A `save "path"` writes only inside the user's home folder (anything else fails), and saving over
  an existing file is classified locally as an overwrite before the app's own panel answers its
  replace prompt.
- **Files by path.** `rename`, `move_file`, `copy_file`, `make_folder`, `trash` and `list_folder`
  take one whole path inside the user's home folder, checked after its links are followed and
  whatever its capital letters, with no wildcard and no shell. Hidden files and folders and what is
  in `~/Library`, except the cloud folders, are refused, and the Trash and the root of a cloud
  account are not renamed, moved or trashed. Nothing is replaced, and nothing is erased: `trash`
  uses the Trash of macOS and counts as a deletion for the policy, and a move that the system
  refuses is not done another way (`runtime/files/`, `runtime/host/files.py`, `runtime/safety.py`).
- **Where text lands.** As shipped, text and pastes go to whatever holds the keyboard and `open_path` opens any
  folder or a document that does not run. On a page that reads single keys, typed letters run as its shortcuts.
  `data/fast.yaml: guards.strict: true` limits text to controls that say they are text fields and paths to folders of
  the home folder.
  A fingerprint binds a risky action to its target, focus and selection. A risky paste also
  captures the clipboard revision from
  `Clipboard.change_count() -> int | None` and is refused when that revision is unavailable. The
  fingerprint includes the revision number, not clipboard contents. The revision is checked again
  before sending the paste shortcut, but the check is not atomic with pasting,
  so a clipboard change in that window is not detected.
- **Background delivery.** With `background.enabled` (on), a command keeps working in its app and
  window after the user switches away: reads and presses use Accessibility, keys are posted to that
  process, and a click, drag, right click, wheel scroll or window move brings its window forward for
  that action or fails with "this needs the window in front". A system-owned shortcut is refused
  rather than posted to a process (`data/fast.yaml: background.system_shortcuts`).
- **Stop and takeover.** Double Escape and physical mouse or keyboard input stop the current
  command. Cancellation is checked before every effect and before each typing or scroll chunk, and
  the runtime releases the inputs it holds when it stops. A delegated live-conversation task sets
  its own stop and never clears a double Escape it did not set (`runtime/realtime/task.py`). A
  running service and a real `--text`
  command (without `--dry-run`) install both stop guards and refuse to start if either guard cannot
  be installed or is no longer healthy; `--dry-run` installs no event taps. If a guard event tap
  stops responding, execution stops.
- **Protected fields and credential masking.** Secure fields are detected per platform and across
  supported languages; their contents are not read or serialized. Copy and cut actions (`copy`,
  `copy #N`, `key cmd+c` and `key cmd+x`) are refused when system secure input is active or
  unreadable, or when the target or a focused control is secure, credential-labelled or unreadable;
  literal `copy "text"` writes only the text the command carries. A copy in a pinned background
  window is refused, without reading selected text, when its focused field is protected or
  unreadable. The runtime masks recognized credential announcements from installed language
  packs as `{secret.N}` in partial and final transcripts before routing. It keeps the same number
  across one utterance. Coverage depends on phrasing and recognition accuracy. Descriptive uses
  such as "password settings" are not masked. Transcript events shown to the client or overlay
  replace spoken secrets and `{secret.N}` placeholders with `•••`. Masking failure hides the
  transcript, and while a secure field has secure input active (or the probe is unreadable) the
  whole transcript is hidden. Masking is phrase-based: it does not detect a credential that was
  not announced. Window text is hidden from a cloud prompt only when it matches a `me.yaml` value or
  a spoken secret (described below). Credential controls, card-like
  numbers and sensitive phrases block local OCR and speculative drafts, and block picture capture
  only while `look.strict` is true, when the pixels are also read for sensitive words; as shipped
  `look.strict` is false and those capture-level checks are suspended (see "Looking at the screen").
  Card-like numbers and sensitive phrases in ordinary window text are not removed from cloud text
  in `content` mode.
- **Explicit egress.** The cloud planner, including a subscription CLI chosen by the user, is
  opt-in. A saved `"cloud": false` keeps planning local even if an account is named or a stored key
  exists; with no saved cloud choice, naming an account is consent, while the terminal `auto`
  account needs `OPENROUTER_API_KEY` in Airflow's keychain and the Mac app requires an explicit
  account choice. An account names a vendor from `data/providers.yaml` (or a `vendor:model` spec),
  validated before use. Stored API
  keys live in the login keychain, not in a project file; usage logs keep
  timings, tokens and cost without payloads. Runtime JSONL logs are owner-only and reject symlinks,
  hard links, special files and foreign ownership; trace files are created owner-only with
  exclusive creation and no symlink following. Opt-in `AIRFLOW_LOG=full` and `AIRFLOW_TRACE` can
  contain payloads. [PRIVACY.md](PRIVACY.md) lists every field, setting and logging path.
- **Partial and draft requests.** With the cloud planner enabled, Airflow can send a request
  while the user is still speaking. A text task draft (`draft.enabled`, off as shipped and
  suppressed while `planner_conversation` is on) sends the current partial transcript and the
  screen read taken when speech began, after unchanged-screen and sensitive-content
  checks, with no history or notes; it is limited to `max_calls` (3) per utterance. A sight draft
  (`draft.sight`, on in `data/fast.yaml`) sends the partial transcript and one picture only when
  looking is on (on by default), `cloud_sees` is `content`, the planner is vision-capable, and the
  picture is unchanged and from the shared allowance; no sight draft
  is made for a request that is a task or an activity.
  Only a plan matching the final request and unchanged read is used, but a draft request is an
  ordinary outbound request: replacing, cancelling or not using it does not retract what was
  sent, and a later final transcript can send another request. A local-selector draft
  (`draft.local`) runs on the Mac and sends nothing.
- **What a cloud request can contain.** The command transcript or draft words, the language, the
  front app's name, the page's address and, with `cloud_sees: content` (the default),
  the window title, up to 220 listed elements with their names (including labels found by local
  OCR), up to 25 visible texts, menu items, non-secure field values, page text from a `read` (up
  to 12,000 characters as a note for that request) and action history with its outcomes and a
  bounded detail of what each action did, masked like the request (a successful `copy` carries the
  first 80 characters of what it took). On a long task above 80 lines history is
  bounded to the first 6 and last 74 lines with a marker saying how many earlier actions are not
  shown. With `cloud_sees: controls`, only safe control names, menu items with a shortcut, and
  history reduced to action verbs with element ids and exact runtime hints are added (a copy is
  reported only as `copy`); window
  title, visible text, field values, OCR elements, page text and pictures are not sent, while the
  transcript, language, app name and page address still leave. In `content` mode,
  card-like numbers and sensitive phrases in ordinary window text are not removed, and values not
  hidden by `me.yaml` or a spoken secret leave as page text.
- **Value hiding.** Before a cloud planner request leaves the Mac, values from `me.yaml` of four or more
  characters (case-insensitive for email and username) and secrets spoken in that utterance are
  replaced with `{me.key}` or `{secret.N}` placeholders throughout the text request, including
  screen text, history, notes and every conversation round, longest values first; shorter `me.yaml`
  values are not hidden. The planner is told only the placeholder names, `me.yaml` is read
  locally and never uploaded, and the executor fills placeholders locally when typing. The cloud
  session refuses a request if secret masking fails or leaves anything other than a `{secret.N}`
  placeholder.
- **Looking at the screen.** On by default (`look.enabled`, `look.always`): a picture of the window
  in front is attached to every turn of a picture-capable planner. A picture can leave only when
  cloud planning is enabled by consent, looking is on, `cloud_sees` is `content`, and the selected
  planner is a vision-capable API or gateway planner; subscription CLI planners are text-only and
  do not receive one. In that case the planner receives an image of the front window or page
  drawing surface, one per turn shared with sight drafts and capped by `long_task.pictures`, in
  turns that cannot be resolved from control names, after a click or drag on a pictured point, or
  whenever `look.always` is on (`runtime/look.py`). A sight draft can send such a picture with
  partial words while the user is still speaking, under the draft conditions above. The image is
  cropped to that surface or window, scaled to one pixel per point and marked with rulers and a
  faint grid; it is not blurred or redacted inside, so what is visible in it leaves as shown. The
  exact app, window and document are verified and the picture is rechecked before sending. With
  `look.strict: true` the capture is also refused for protected fields, sensitive text or card
  numbers, and the pixels are read for sensitive words; as shipped
  `look.strict` is false, so those capture-level checks are suspended. A planner on a
  server of this Mac can be given the picture too when its model reads one, and that picture does
  not leave the Mac. `cloud_sees: controls` sends no picture. A click or drag on a point is judged
  by the rules on what is at that point, read locally just before acting: every word around the
  point, or the accessibility name for an icon with no text. Ambiguous or out-of-window points are
  refused. Direct mode rejects unreadable points. A readable area can have no text, so a visual
  action can still miss the intended object. The executor checks the point again before acting.
- **A live conversation.** With `conversation` set to `gemini` or `openai`, Airflow streams the
  microphone audio to that provider and follows the turn as it happens. While its `look_always`
  setting is on (the default) it sends the provider pictures of the front window through the same
  picture gate as above (governed by `look.strict`), and the short answers
  its tools return about the screen (a found reference, or a yes or no). One actor at a time: while
  a delegated long task runs on a worker thread through the consented cloud planner, `act` and
  `mark` are refused as busy, and the task's own stop is separate from the conversation's. The
  provider's spoken reply plays on the Mac. Both backends are implemented and unit tested with
  fakes; live verification against the services is pending. A normal spoken command never sends
  audio.
- **Result checks.** With `judge.enabled` (on), a fast model is asked typed yes or no questions
  about the screen (is the task done, did the last step work, does a request that
  opened results want more than the page) with a time limit
  and a deterministic local fallback; a planner that sees only controls, a subscription program and
  a disabled judge are never asked. The question carries the request, up to 20 recent action lines,
  the screen text and the turn's picture when there is one, never the value of a secure field, and
  the values of `me.yaml` that the screen shows are not replaced in it. It goes to the planner's
  provider, or to the vendor that `judge_model` names as `vendor:model`, also when the planner is on
  this Mac. The judge that decides whether always-listening speech was addressed is re-resolved
  when the account or the cloud consent changes (`runtime/addressing.py: ConnectedJudge`).
- **Guide mode.** With `mode: guide`, only the showing lines run (draw, note, erase, read, answer,
  look, wait, done) and every other action line is refused with a reason the planner is told
  (`runtime/guide/`), so a guide session cannot change the Mac. It is enforced when a command starts
  and before every action, including an action fired from a partial transcript (`runtime/live.py`,
  `runtime/guide/gate.py`). The MCP server exposes guide as an action mode that carries out no
  action.
- **Other credentials.** The app does not read, copy or open another program's credential files or
  settings. When a subscription planner is selected, it runs the provider's official CLI
  unmodified, as the user would from a terminal, in an empty temporary folder, with tools disabled
  or sandboxed read-only and no saved session or user settings. It does not read, copy or forward
  credentials or sign in on its own; connecting a subscription runs the official CLI login flow
  only when the user asks for it. The planner CLI receives only an allowlisted subset of the
  inherited environment: `HOME`, `PATH`, `USER`, `TMPDIR`, locale variables, proxy and certificate
  variables, and `CLAUDE_CONFIG_DIR` or `CODEX_HOME` when present. Other variables from Airflow's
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
System Settings pane; macOS grants and revokes them, not Airflow.

These are access checks, not a sandbox. A granted permission lets the process use the ability macOS
allows, which can be attributed to the terminal or app that launched it, and the safety gate and
stop guards still decide whether a particular action runs. A stop cannot reverse a completed action.

There is no telemetry. Security tests are in `tests/`; the historical static audit and later
decisions are in [AUDIT.md](AUDIT.md) and [DECISIONS.md](DECISIONS.md). See [PRIVACY.md](PRIVACY.md)
for data flows and logging.
