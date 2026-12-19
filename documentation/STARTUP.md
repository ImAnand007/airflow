# Freefall startup strategy

Strategy proposal written on 2026-12-16 and reviewed on 2026-12-19. It is a proposal for
discussion, not a closed decision: accepted items move to [DECISIONS.md](DECISIONS.md) and become
tasks in [ROADMAP.md](ROADMAP.md), [NEXT.md](NEXT.md) or [LATER.md](LATER.md). Unless marked
otherwise, items described as planned or proposed are future work, not shipped features. Current
measurements and open work live in those documents and in [AUDIT.md](AUDIT.md).

## 0. Summary for a five-minute decision

- **Reference point.** OpenAI Skydive is the clearest public reference for a voice-driven desktop
  agent, and the comparison below is meant as inspiration, not as a clone target. As reported in
  December 2026, it launched on 14 December inside ChatGPT for Mac (macOS 26+, Apple Silicon), uses
  a cloud model (GPT-6.1 Terra as reported) with live video and voice, starts at US$100 per month,
  is not offered in the EEA, United Kingdom or Switzerland on Pro plans, and has no documented
  Spanish support.
- **Where Freefall wins, in order of strength:**
  1. **Truly local and free.** No audio or video leaves the machine on the local path, no weekly
     quota, modest hardware, and macOS, Windows and Linux.
  2. **Multilingual as a first-class citizen.** Rioplatense Spanish, Spain Spanish and English
     learn from data packs rather than from translated UI strings.
  3. **Local voice Routes (planned).** Record a repetitive task in any app, with or without an API,
     save it as a verified Route, and repeat it by voice with automatic repair when the UI changes.
  4. **Visible trust.** Risk classification, confirmation bound to the exact action, undo, local
     audit trail, structural prompt-injection defense and secure-field handling. Some are already
     implemented; the user-facing pieces are planned.
  5. **Coverage.** Windows, Linux (X11 and Wayland with consent), macOS Apple Silicon and Intel,
     all countries, no geoblocking. Windows and Linux are planned; macOS is the current baseline.
- **Golden rule.** No new idea enters the product until the main path (voice, rules, local
  selector, pixel VLM when needed, optional planner) is reliable end to end on all three
  platforms, and a Route can be recorded, run, undone and repeated by voice. Everything else is a
  demo multiplier, not the product.
- **Business model (proposed).** Free Apache-2.0 local core; low-cost Pro for Latin America
  (roughly US$8-12 per month with local pricing and local payment methods); Team and Enterprise
  plans (shared Route library, audit, SSO, per-app policy); optional cloud swarm and QA services
  as a separate revenue line.
- **Swarms do not contradict "local" if they are optional.** One local instance is the product;
  many instances in virtual machines are a QA and bulk-automation tool for teams, sold separately.

## 1. Reference point: OpenAI Skydive (December 2026)

Claims about OpenAI Skydive below are as reported in public material available at the time and
should be re-verified before external use.

| Dimension | Reported reality | Freefall opportunity |
|---|---|---|
| Scope | ChatGPT app for macOS 26+, Apple Silicon; Windows "soon" | Mac Intel, Windows, Linux and 8 GB machines (cross-platform planned) |
| Model | GPT-6.1 Terra (as reported) in the cloud with continuous desktop video and audio | Pixels and audio stay on the machine; zero marginal cost on the local path |
| Price | Pro US$100/200/500 per month; Business Premium US$100 per user; credits per second; 5-25 hours per week by plan | Free local core; no quota; paid tiers optional (proposed) |
| Countries | Pro outside EEA/UK/CH; Spain excluded; Business Premium available globally | Worldwide, including Spain and Latin America, with local payment methods (planned) |
| Languages | No documented Spanish voice or commands; documentation in English only | `es` pack with voseo, tuteo and infinitives, `es-AR`/`es-ES`, phrase-level language switching |
| Speed | Vendor reports 17x/26x faster than prior computer use and OSWorld 2.1 around 2 minutes versus around 11 minutes | Measured local baseline: rules avoid models, selector decisions around 101 ms on an M3 Pro, speech updates 84-88 ms; page waits and fallback dominate |
| Safety | Reported pause before send/delete, but not before submitting a form or approving a purchase; no per-app blocklist or audit logs | Deterministic safety gate outside the model, confirmation tied to the exact action, local audit trail (planned), consent and private lists (in progress) |
| Privacy | Video and audio are not stored but are transmitted; enterprise reviewers cite this as a blocker | Audit-friendly open source, no telemetry, explicit egress; private apps and sites stay local |
| Experience | Fast and slow modes, custom cursor, "show me where", on-screen drawing, interruptible | "Show me how" overlay and arrows, undo, honest background mode (planned) |
| Cost | Reported weekly quotas consumed quickly; background listening consumes quota | Predictable cost: US$0 on the local path |

**Conclusion.** Freefall does not need to beat a frontier model. It wins on what a cloud-first
product cannot be: local, inexpensive, universal, multilingual, auditable and reliable.

### 1.1 Market context

- Desktop agents and "record everything" products validate demand, but recording alone has not
  sustained consumer businesses. Value lies in completing tasks and saving hours.
- Cloud computer-use products across major vendors validate the category and leave room for a
  local, private, multilingual and modest-hardware alternative.
- Investors fund computer-use projects, but the space is crowded with generic cloud agents.
  Differentiation has to be local, private or vertical.
- The Latin American SaaS market is large and AI adoption is growing, but do not build a pitch on
  inflated TAM numbers. Build it on hours saved and 20-30 willingness-to-pay interviews.
- Do not promise one license and change it later. Keep license boundaries explicit from day one.

## 2. Positioning and value proposition

**Draft tagline:** Freefall is the desktop agent that runs entirely on your computer, understands
the languages you speak, does tasks for you and records your recurring tasks as Routes so any
agent can use them as tools. Free, private, on Windows, Linux and Mac. Cross-platform support,
Routes and third-party agent use are planned; see the current state in [NEXT.md](NEXT.md).

**Pillars:**

1. **Local first, cloud optional and explicit.** The happy path never touches the internet. When
   more intelligence is needed, the user chooses: an existing subscription through the official
   CLI (see section 5.2), an own API key or a larger local model. Screen content is never sent
   without an explicit preview and opt-in. Current egress rules are documented in
   [PRIVACY.md](PRIVACY.md); the preview UI and additional safeguards are planned.
2. **Multilingual for real.** Translating the UI is not enough: voseo and tuteo transcription,
   data-driven language packs under `data/lang/<code>.yaml`, localized app and site names,
   phrase-level language switching and public benchmarks per variant (`es-AR`, `es-ES`, `es-MX`)
   with real voices. Public benchmarks are planned.
3. **Local Routes by voice (planned).** A Route is a verified step sequence for an app. It is
   recorded by showing or speaking, compiled into a deterministic fast path, and repaired with a
   VLM when the app changes. The user repeats it by voice as often as needed, and it stays on the
   machine.
4. **Visible trust.** Risk traffic light (read, write, submit, pay, delete, terminal), confirmation
   bound to the exact action (recipient, amount, text), undo with a restore point, local encrypted
   audit trail, structural prompt-injection defense and secure fields blurred before any model or
   capture. The deterministic gate exists; the visible UX and audit trail are planned.
5. **Universal.** Free core, no geoblocking, Windows, Linux and macOS, modest hardware (8 GB with
   a 2B model, 16 GB with a 4B model), with real accessibility as a first-class use case.

**What Freefall is not:** a general-purpose chatbot, a cloud agent army or "record your whole
screen forever". It is the local, multilingual operating system for repetitive desktop tasks.

## 3. Differentiation by axis

### 3.1 Speed: one cloud round trip per task, not per click

OpenAI Skydive reportedly pays a video round trip per step. Freefall's architecture can avoid
that if it is finished:

- **Rules without a model** (`runtime/fast.py`): app, folder and site opens are common tasks
  resolved without inference. Grow rule coverage and publish real measurements from the end of
  the last voiced sample, not from worker entry (see [AUDIT.md](AUDIT.md), Latency section).
  Current baseline on an M3 Pro: 191 ms median and 414 ms p90 to the first action across 50
  spoken commands, from a single speaker; this is not a population estimate.
- **Accessibility tree first, pixels second.** Prefer names from the accessibility tree; send only
  the tree diff between steps instead of the full screen. The diff exists in the codebase but is
  not yet wired into the planner loop (planned).
- **One-pass selector (target around 100 ms).** Replace greedy generation with a scorer over
  candidate and action pairs plus `wait`, `clarify`, `absent` and `done`, constrained decoding to
  shortlist IDs and a cached KV prefix. The current selector (Qwen3-0.6B with a project adapter,
  6-bit MLX) already decides around 101 ms; the one-pass scorer is a measured next step, not a
  guarantee.
- **Local screen VLM only when needed.** Candidate models are Qwen3.5-4B Q4 (Apache 2.0) or
  Qwen3.5-2B on small machines; crop to the active window, 1024-1280 px on the long edge (around
  900-1100 visual tokens), no chain of thought and short JSON. Planning budgets to validate in
  Phase 0, not measurements from this repository: 1.5-3 s on an Apple base model, 0.8-1.8 s on an
  RTX 4050/4060, 3-7 s on CPU with a 2B model.
- **Multi-step task loop (planned).** An optional cloud or large local planner streams a short
  list of intents; the local selector grounds and executes each one while the next arrives. One
  round trip per task instead of one per step.
- **Always publish two numbers:** time to first action and time to task completion, with hardware,
  language, voice conditions and fallback rate stated.

### 3.2 Trust and safety as product

| Feature | Concrete design | Why it matters |
|---|---|---|
| Risk classification | `runtime/safety.py` classifies the real effect (read, write, submit, delete, pay, terminal, secure field) using app and focus context; a three-color UI makes it visible (planned) | OpenAI Skydive reportedly pauses before send/delete but not before forms or purchases; Freefall treats every risky effect through the gate |
| Exact approval | Dialog naming recipient, subject, body or amount; consent bound to the action state and invalidated if the target changes; refusal ends the request | Prevents transferable approval and stale consent; hardening tracked in [AUDIT.md](AUDIT.md) |
| Undo (planned) | Restore point before each action: file snapshot when possible, form text, inverse action where the app offers one; visible "undo last" stack | No mainstream consumer agent has solved it; strong demo and safety story |
| Local audit trail (planned) | Encrypted SQLite database (key in Keychain, DPAPI or secret-service), per-action record with optional capture, reason and outcome, configurable retention and audit export | Enterprises and regulated sectors need it; cloud-first products do not offer it |
| Prompt-injection defense | Screen text and AX labels are data, never instructions: structural separation, only user voice and keyboard express intent, restricted verbs and IDs, abstain on uncertain context | Visual injection is a documented attack; this is a category requirement |
| Secure fields | Detect password and secure fields on all three platforms; blur cards before capture or model use; never store sensitive input | Demonstrable privacy and compliance |

### 3.3 Local Routes: record once, repeat by voice (planned)

1. **Record** a task: the user does it once, or dictates it and the agent executes it.
2. **Compile** the trace into a versioned Route: steps with accessibility selectors, visual
   fallback, preconditions, expected effect and risk classification. No arbitrary code.
3. **Certify:** run it three times in dry mode and for real, storing before/after evidence.
4. **Repair:** when a step fails because the UI changed, a VLM finds the new control, the step is
   updated, the diff is shown and the Route is certified again.
5. **Repeat by voice:** "do the usual invoice", "load yesterday's data". Every step passes the
   safety gate, and a high-risk Route always asks for local confirmation.
6. **Sign and share:** Routes signed by author, version and hash; a local shareable library later,
   without remote execution. Phase 2.

**Launch demo idea:** an accounting system has no API. Record the workflow once with Freefall,
then say "enter client X's invoice" and Freefall runs it on the desktop, asking for confirmation
before issuing the invoice.

### 3.4 Multilingual support: the moat OpenAI Skydive is unlikely to build

- **Data.** The existing 51 single-speaker Spanish recordings are evaluation-only (around 13.4%
  word error rate and 88% rule agreement after language fixes, not a population estimate). A
  consented corpus is needed for Rioplatense Spanish, neutral Spanish and English, with multiple
  microphones, background noise, oversampling of voseo and infinitives, code-switching such as
  "open WhatsApp and send a voice note", and minimal pairs for brand names.
- **Speech recognition.** Keep Parakeet v3 as the macOS default (84-88 ms per update on short
  samples in this environment). The per-language small models (`Moonshine Streaming Tiny` and
  `Earlybird-29M`, both MIT) run through the Earlybird engine. Evaluate `sherpa-onnx` on
  Windows/Linux for the same role (planned). Publish WER by variant and word latency.
- **Command normalization.** YAML packs per language with voseo, tuteo, infinitive forms,
  articles, filler words, negations and corrections ("no, wait, go to..."). Language scoring comes
  from the packs, not the model.
- **Model.** Qwen3.5 is multilingual (Apache 2.0), but the advantage comes from grounding data
  and the Spanish evaluation set, not from choosing the model alone. A public open benchmark
  "ES-GUI" (Spanish commands over Spanish and English UIs) would be strong technical marketing
  (planned).
- **Variants (planned).** `es-AR` default in Argentina, `es-ES`, `es-MX`, and `es-CO/CL/PE`
  inheriting from `es`, with system detection and a manual override. Current repository ships
  `data/lang/es.yaml` and `data/lang/en.yaml`.

### 3.5 Out-of-the-box ideas and verdicts

| Idea | Verdict | When and how |
|---|---|---|
| Local voice Routes | **Wedge, build now** | Record, repeat and repair tasks in any app (planned) |
| Visual QA for developers | **Yes, first B2B channel** | "Test my app like a clumsy user" by voice, report with video |
| Delegate to a large model or the user's subscription | **Yes, with legal care** | CLI adapter, never touch credentials (see section 5.2) |
| Agents that talk to your computer (WhatsApp, email) | Later | Opt-in gateway with allowlist and confirmation; high security risk |
| Family mode (authorized remote task) | Marketing demo, not product | Marketing video; real implementation after identity and approval |
| Signed Route store | Yes, phase 2 | Signing and reputation from day one in the format |
| Camera for paper and delivery notes | Yes, SMB vertical | Camera OCR and assisted entry; strong demand in Latin America |
| Gaze plus voice, finger pointing | No priority | Webcams are imprecise; demo only if spare time |
| System hearing (meetings to actions) | Yes, as a Pro module | Local transcription and task extraction; consent for meetings |
| Two-way voice and interruption | Yes | Double Escape and takeover exist; add TTS barge-in (planned) |
| Phone as sensor and ADB control | Phase 3 | Start with photo/QR to the agent, then ADB with strong confirmation for money |
| Background or silent mode | **Yes, but honest** | Native AX/UIA/AT-SPI actions and per-window capture; real isolation only with VM, Xvfb or Sandbox; macOS has no parallel desktop |
| "Show me how" arrows | Yes, strong demo | Overlay exists; extend to point-and-wait with animated arrows (planned) |
| Undo | Yes | Restore point per action; files, forms and apps with an undo API (planned) |
| Risk traffic light | Yes | Gate exists; turn it into visible UX (planned) |
| Local audit trail | Yes | OS-encrypted SQLite; retention and export (planned) |
| Prompt-injection defense | Yes, requirement | Structural separation, restricted verbs and IDs, malicious-label tests |
| Secure fields | Yes | OS secure input and card blur |
| Route self-repair | Yes | Compile, VLM heal, diff and recertify (planned) |
| Screen translator | Yes, Pro | Translate UI text and operate in Spanish; uses the language advantage (planned) |
| Real accessibility (blind and low-vision users) | **Yes, with grants and partners** | Describe the screen and operate by voice; high impact, possible funding and press; do not neglect the core |
| Local memory "where did I see that?" | Yes, opt-in | Only over Routes, action history or explicit recording; never always-on by default |
| Shadow learning and task mining | Yes | Detect repetition locally without recording everything, and propose "record this as a Route?" |
| Swarm (several instances in VMs) | **Yes, as a separate product** | See section 6; does not break "local" if optional and for teams |

## 4. Cross-platform architecture

### 4.1 Platform layer: contracts, not `if os.name`

Keep the current `Snapshot`, `Element` and `Action` contracts and add one adapter per system.
All backends must be injectable and testable with fakes (rules 1 and 2 of `AGENTS.md`).

| Contract | macOS | Windows (planned) | Linux (planned) |
|---|---|---|---|
| Accessibility tree | AX via PyObjC (current) | UI Automation 3 via `uiautomation`; later a C#/FlaUI helper if the tree is slow; cache requests, limit nodes; `Invoke` and `Value` for silent mode | AT-SPI2 over D-Bus (`gi.repository.Atspi`), X11 and Wayland; depth and node limits; `Action.do_action`, `EditableText` |
| Capture | ScreenCaptureKit (pyobjc) per window; native Vision OCR (current) | `mss`, Pillow `ImageGrab(window=HWND)` or dxcam | X11: `mss`; Wayland: ScreenCast portal to PipeWire (consent and `restore_token`) |
| Input | CGEvent and AX | `SendInput` and UIA patterns; note UIPI with elevated windows | X11: XTest; Wayland: RemoteDesktop portal and libei/EIS (or `Notify*`), prefer AT-SPI actions |
| Secure fields | `AXSecureTextField` | UIA `IsPassword` | AT-SPI `password-text` role |
| Coordinates | Logical points (divide for Retina) | Normalize DPI | Compositor scale |
| Background and isolation | AXPress in the background; real isolation only with a VM (Virtualization.framework) | UIA patterns without focus; isolation with Windows Sandbox, Hyper-V or RDP | AT-SPI without focus; real isolation with Xvfb (private `DISPLAY` and own AT-SPI bus) or wlroots headless |
| Honest limits | No Xvfb-style parallel desktop | UIPI blocks input to elevated windows | Wayland has no silent global capture or input; per-session portal consent; no programmatic focus without an activation token |

### 4.2 Local inference and model licensing

- **Common runtime:** `llama.cpp` with GGUF (CPU, Metal, CUDA, Vulkan) and `llama-server` on
  loopback for the local VLM and local planner. On Apple Silicon, MLX and `mlx-vlm` for the VLM
  and selector (faster than Metal in published benchmarks).
- **Default models under permissive licenses:**
  - Current selector: Qwen3-0.6B with the project adapter, 6-bit MLX, plus the
    `multilingual-e5-small` prefilter (MIT). The candidate one-pass scorer is
    `Valen-Decision-1.5-2B` (Apache 2.0) or a project distillate, measured before adoption.
  - Level A (16 GB or more, Apple Silicon or GPU, planned): Qwen3.5-4B Q4 (Apache 2.0) for screen
    understanding and grounding, no thinking, short JSON output.
  - Level B (8 GB or CPU-only, planned): Qwen3.5-2B Q4 or UI-Venus-1.5-2B for pure grounding. The
    current icon pointer defaults to `inclusionAI/UI-Venus-1.5-2B` (Apache 2.0).
  - Auxiliary: `multilingual-e5-small` int8 ONNX Runtime or the current packed encoder,
    RapidOCR/PaddleOCR ONNX for dense text (or native OS OCR), and `sherpa-onnx` for cross-platform
    speech to validate against Parakeet MLX.
  - **Avoid:** Qwen2.5-VL-3B and Holo1.5-3B (research or non-commercial licenses), UI-Venus-2 until
    its license is confirmed, and Moondream3.1 if hosted inference is offered.
- **License whitelist:** only Apache-2.0, MIT or CC BY assets in the core. Attribution and
  preserved notices live in [THIRD_PARTY.md](THIRD_PARTY.md); vendored code in `vendor/` is never
  modified.
- **Memory budget:** 4B (around 3.4 GB), selector, speech and embeddings total roughly 6-8 GB
  resident as a planning estimate. Load the VLM lazily on 8 GB machines and default to a 2B model.
  The current selector at 0.6B is smaller than this estimate assumed.
- **Latency hygiene:** active window rather than whole screen, downscale, per-model prompt and
  parser contract, prefix cache, debounce partial speech, downloads only during installation with
  hash verification (`data/models.lock.json` exists).

### 4.3 Phase plan

| Phase | Scope | Exit criterion |
|---|---|---|
| 0 (2-3 weeks) | Close remaining [AUDIT.md](AUDIT.md) findings on macOS and complete a full live run; spike UIA/AT-SPI snapshots; benchmark Qwen3.5-2B/4B and UI-Venus in llama.cpp and MLX; measure `sherpa-onnx` in Spanish | Real numbers per hardware; pinned `llama.cpp` version; fallback to Qwen3-VL if needed |
| 1 (4-6 weeks) | Windows parity: UIA, capture, input, DPI, `llama-server` VLM and selector GGUF, ONNX e5/OCR, speech | Task suite and safety tests with fake backends pass on Windows |
| 2 (3-5 weeks) | Linux X11/XWayland: AT-SPI2, mss, XTest, isolated Xvfb mode | Suite passes in an X11 session and in Xvfb |
| 3 (4-6 weeks) | Wayland: ScreenCast, RemoteDesktop and libei, persistent consent, AT-SPI first, clear per-compositor errors | First-run flow on GNOME and KDE; no silent fallback to X11 |
| 4 | Optional acceleration (Windows ML, QNN or OpenVINO only if it wins on p95), signed packaging and updater | Keep only what improves measured metrics |

**Packaging (planned):** signed native installers (notarized `.app`, MSI/MSIX, AppImage/Flatpak
or `.deb`), model downloads with verification, per-OS permission onboarding (TCC on Mac, UAC on
Windows, portals on Linux) and `--doctor` diagnostics. The Python core can be packaged with
PyInstaller or Briefcase; the native launcher and overlay helper are small. A signed public release
is still pending.

## 5. Modules still missing for a startup product

### 5.1 Route engine (`routes/`, planned)

Versioned YAML/JSON format, signed: metadata, target apps and sites, parameters, steps (`press`,
`type`, `key`, `scroll`, `wait_for`, `assert_effect`), preconditions, per-step risk, accessibility
selector with visual-grounding fallback, and version history. Local encrypted store, exportable
and importable. CLI: `freefall route record`, `freefall route test`, `freefall route publish`,
`freefall route heal`. Deterministic runner that does not call a VLM unless a step deviates; each
step verifies its effect before advancing. The base exists in `runtime/session.py` and
`runtime/executor.py`; the Route layer and tree diff are still missing.

### 5.2 Delegating to the user's subscription (legal and technical, opt-in)

**Hard rule:** never read credential files (`~/.claude/.credentials.json`, `~/.codex/auth.json`,
another app's keychain), never implement OAuth login for the user, and never forward tokens. As of
December 2026, Anthropic's policy prohibits using subscription credentials from third-party apps
but allows each user to run the unmodified Claude Code binary with their own account; OpenAI
offers "Sign in with ChatGPT" for local open-source apps, plus a form for paid or hosted products.
Policies change, so review this quarterly.

Design:

- `PlannerBackend` interface: `local` (default), `api_key` (Anthropic, OpenAI, Google,
  OpenRouter), `claude_cli`, `codex_cli`, `opencode` and `openai_compatible`.
- `claude_cli`: detect the installed binary and run `claude -p --output-format json
  --json-schema` with the user already authenticated. Never use `--bare` unless an API key is
  present. Document that it runs with the user's account and is experimental and explicitly
  enabled. Do not use Anthropic brand names in the product or imply a partnership.
- `codex_cli`: `codex exec --json --output-schema`; read-only sandbox by default; for a paid
  product request SIWC and use the Codex app-server with SIWC tokens.
- `opencode`: embedded SDK or subprocess; the user connects their own providers.
- A remote backend only plans (it returns action lines or a list of intents). Execution, grounding
  and the safety gate stay local. Before sending anything: blur PII, show a preview of what leaves
  and where, and record it in the audit trail (planned). Own API keys are the default supported
  path; subscription adapters are always opt-in.

The current repository already has explicit API-key and subscription account paths; the formal
`PlannerBackend` contract and the preview and audit safeguards remain planned. See
[PRIVACY.md](PRIVACY.md) for current egress behavior.

### 5.3 Memory, shadow learning and "show me how"

- **Preference memory** already exists (`runtime/memory.py`) and stays local. Add "where did I see
  that?" only over opt-in indices (Routes, encrypted history, explicit captures), never
  always-on recording by default.
- **Shadow learning (planned):** detect repetition locally (normalized action sequences with
  counts and time windows, no content stored), propose "record this as a Route?" and show the
  Route preview.
- **Show me how (planned extension):** guide mode draws an arrow or circle in the overlay (the
  overlay protocol exists) and waits for the user's action; also teaches a Route step by step.

## 6. Swarms without betraying "local"

Three clear levels:

1. **One machine (default):** local Freefall with a task queue and isolation where possible
   (Linux Xvfb, Windows Sandbox, macOS VM). The user notices nothing.
2. **Local hive (Pro/Team, planned):** N workers on the same LAN or company VMs, each with its own
   Freefall instance and the same Route engine; a lightweight coordinator distributes tasks and
   consolidates evidence. Use cases: parallel visual QA across 10 browsers or VMs, bulk invoice
   processing at an accounting firm.
3. **Managed swarm (separate revenue, planned):** cloud or self-hosted enterprise service where a
   customer uploads a Route and N VMs execute it; charge per execution or seat. No user data
   needs to leave if Routes are deterministic and the VMs belong to the customer.

Technically, abstract `Machine` (local host, Linux QEMU/Xvfb VM, Windows Sandbox/Hyper-V, macOS
Virtualization.framework) and `RunWorker` with the same action and report protocol; tests use fake
machines. Start with Linux (cheapest and headless) and document Windows/macOS deployment. Do not
promise "a swarm on your 8 GB laptop": state memory and CPU budgets explicitly.

## 7. Repository and business organization

### 7.1 Proposed structure (evolutionary, do not break what works)

The current repository map and target contracts are documented in
[ARCHITECTURE.md](ARCHITECTURE.md). The proposed long-term layout is:

```
runtime/            # core; split into subpackages without changing contracts
  core/             # actions, session, safety, memory, live loop (OS-agnostic)
  platform/
    mac/            # axtree, executor, capture, secure, permissions (current)
    windows/        # UIA, SendInput, capture, secure (planned)
    linux/          # AT-SPI, X11/Wayland portals, capture, secure (planned)
  vision/           # OCR, VLM grounding, tree diffs (planned)
  planner/          # rules, selector, backends (planned contract)
routes/             # format, recorder, compiler, runner, healer, signer, store (planned)
protocol/           # core to client protocol (current)
clients/macos/ desktop/  # macOS client, menubar or tray, overlay, onboarding per OS
transcription/ action/ training/ benchmark/ tests/ data/ vendor/  # as today
documentation/
proprietary/        # paid edition (team, sync, admin, audit), separate license (proposed)
tools/packaging/    # per-OS build, signing, notarization, installers
```

- **Freeze contracts first:** `Action`, `Snapshot`, `Element`, `PlannerBackend` and
  `PlatformBackend`. Add contract tests per backend with fake fixtures.
- **Licensing:** the core is Apache-2.0 ([LICENSE](../LICENSE)). Vendored third-party code under
  `vendor/` keeps its own MIT license; notices are preserved in [LICENSE-MIT](../LICENSE-MIT) and
  [THIRD_PARTY.md](THIRD_PARTY.md). Any paid `proprietary/` edition would use a separate
  source-available license (proposed). Decide DCO versus CLA now: relicensing in the future requires
  CLAs or retained copyright. Map licenses per directory from day one and do not surprise users
  later. Register the trademark and domains before launch; do not use third-party brand names in
  the product name or logo.
- **Technical governance:** keep each major decision as a short entry in
  [DECISIONS.md](DECISIONS.md); keep [CONTRIBUTING.md](CONTRIBUTING.md) with DCO, mandatory
  fake tests and no new dependencies without approval; maintain [SECURITY.md](SECURITY.md) for
  responsible reporting and [PRIVACY.md](PRIVACY.md) for exact egress; run a
  macOS/Windows/Linux CI matrix with fake tests and lint.

### 7.2 Minimum team and focus

- **Now (pre-seed):** one technical founder, one cross-platform/ML developer, one part-time voice
  and UX designer. Do not hire sales before 10 paying users or 3 B2B pilots.
- **Founder priorities:** finish the live run and reliability on macOS, then Windows; delegate or
  cut the rest. Trying to build 30 features at once is the biggest risk to the project.
- **External advice:** an enterprise/security advisor and an SMB accounting advisor for the Routes
  pitch.

### 7.3 Business and pricing (proposed)

| Plan | Target price | Content |
|---|---|---|
| **Free local** | US$0 | Full local core: voice, selector, local screen model (2B or 4B by device), 3 saved Routes, complete safety. No telemetry, no mandatory account |
| **Pro** | US$8-12 per month, local equivalent (PPP) | Unlimited Routes, extended local history and memory, screen translator, guide mode, TTS and barge-in, priority access to models, advanced auto-repair |
| **Team** | US$20-25 per seat per month | Shared library of signed Routes, per-app admin policy, exportable audit, SSO, 5+ seats |
| **Enterprise / Swarm** | Annual contract | On-premise, integrations, SLA, VM hive, support |
| **Cloud fallback** | Optional credits or "use your subscription" | The user is never forced; local is the default |

Latin American payments: Mercado Pago or bank transfer in Argentina, Pix in Brazil, SPEI, card or
OXXO in Mexico, international cards and stablecoins only if they add value; prices in local
currency indexed. Onboarding and support through WhatsApp; local invoicing (AFIP, CFDI, NF-e) from
the first paying customer. Validate willingness to pay with 20-30 interviews before setting prices.

### 7.4 Pitch metrics instead of inflated TAM

- Complete task success rate, by language and OS, with and without cloud.
- p50/p95 time to first action and time to task completion.
- Percentage of commands resolved without a model and Routes executed without cloud.
- Human interventions per 100 runs; unsafe attempts blocked.
- Weekly active Routes per user; estimated time saved.
- Cost per task (local near US$0) versus cloud credits (OpenAI Skydive).
- Four-week retention and referrals in Latin America; time from demo to first repeated voice task.

## 8. Strategic roadmap (90 days, 6 months, 12 months)

Dated targets from the 2026-12-16 proposal. Treat them as priorities, not commitments; the current
operational order is in [ROADMAP.md](ROADMAP.md) and [NEXT.md](NEXT.md).

**Days 1-14:**

1. Fix critical and major bugs and security holes from [AUDIT.md](AUDIT.md).
2. Complete the live run on macOS (`benchmark.run --set live50 --brain mlx` or the current
   equivalent) and record an honest demo video with numbers.
3. Freeze contracts and add fake tests for `PlatformBackend` and `PlannerBackend`.
4. Spike Windows/Linux UIA/AT-SPI and benchmark Qwen3.5-2B/4B and UI-Venus in llama.cpp/MLX.
5. Decide license and CLA policy, register domain and trademark, and write
   [PRIVACY.md](PRIVACY.md) and [SECURITY.md](SECURITY.md). Some of these already exist; keep
   them current.

**Days 15-60:**

6. One-pass scorer (around 100 ms) and multi-step task loop with one round trip per task
   (section 3.1).
7. Route engine version 0.1 plus record/run/undo and 5 example Routes (invoicing, data entry, web
   form, calendar, files).
8. Risk traffic light, undo, local audit trail, prompt-injection defense and secure fields in the
   UX.
9. Windows closed alpha with 5 users; start 20 interviews with SMBs and developers.
10. Publish ES-GUI benchmark v0 and multilingual evaluation data.

**Days 61-90:**

11. Full human control: gestures, forms, clipboard and desktop apps.
12. Linux X11 plus isolated Xvfb; Wayland alpha on GNOME/KDE.
13. Public Mac and Windows beta with a signed installer; 3 B2B pilots (accounting firm,
    e-commerce, development team for visual QA).
14. Apply for grants (accessibility and local AI) and prepare a pitch with own metrics.

**6 months:** functional parity on three OSes (Wayland beta), paid Pro with local pricing, signed
Route store v0, guide mode and screen translator, 100+ weekly active users, first recurring
revenue, measured Route auto-repair.

**12 months:** Team and Enterprise with SSO, audit and policies; QA hive or swarm; accessibility
module with partners; phone integration (photo/QR and ADB with stronger confirmation); Latin
American expansion (Brazil, Mexico, Spain); pre-seed or seed round, or profitability through
enterprise services.

## 9. Risks and mitigations

| Risk | Early signal | Mitigation |
|---|---|---|
| OpenAI adds Windows, more languages and lower prices | Roadmap announcements | Differentiation is not only price: local and auditable privacy, voice Routes, Latin America, modest hardware; build community and multilingual data quickly |
| Other local agents copy features | Releases from competing local agents | Execution speed, language quality, local Routes and safety; open the Route format as a standard |
| "Local" is slow or does not run on 8 GB | p95 over 5 s on CPU | 2B/UI-Venus models, window cropping, native OCR, rules-and-accessibility-only mode, per-hardware benchmark suite |
| Wayland/macOS block silent control | Portals denied | Be honest: silent mode through accessibility actions, isolation through VMs/Xvfb, clear per-compositor guide |
| Subscription fallback prohibited by terms | Policy changes from Anthropic or OpenAI | Decoupled adapter, own API keys as default, never credentials; review quarterly |
| Prompt injection or dangerous actions | Public incident | Deterministic gate, exact confirmation, adversarial tests, bug bounty; publish Security and Privacy documents |
| Complexity of 30 features | Nothing ships | Focus rule: one vertical and one wedge per quarter; the rest goes to [LATER.md](LATER.md) |
| Model or data license problem | Non-commercial model in the build | License whitelist in CI/SBOM; only Apache-2.0, MIT or CC BY in the core; notices in [THIRD_PARTY.md](THIRD_PARTY.md) |
| Company changes its license | Revenue pressure | Clear Apache-2.0 core from day one, `proprietary/` separate, registered trademark |
| Privacy claim diverges from code | Docs and telemetry review | Keep [PRIVACY.md](PRIVACY.md) authoritative, default to fail-closed local paths, test egress payloads |

## Local references

- [README.md](../README.md): product overview and setup.
- [DECISIONS.md](DECISIONS.md): accepted technical and product decisions.
- [ROADMAP.md](ROADMAP.md) and [NEXT.md](NEXT.md): current milestones and next steps.
- [LATER.md](LATER.md): deferred ideas.
- [ARCHITECTURE.md](ARCHITECTURE.md): repository map and target contracts.
- [AUDIT.md](AUDIT.md): bugs, security, latency and product gaps.
- [PRIVACY.md](PRIVACY.md) and [SECURITY.md](SECURITY.md): egress rules and threat model.
- [THIRD_PARTY.md](THIRD_PARTY.md): third-party code, models, licenses and attribution.
- [BENCHMARKS.md](BENCHMARKS.md) and [RESEARCH.md](RESEARCH.md): measurement methods and baselines.

## External references (consulted 2026-12-16)

**OpenAI Skydive (inspiration and comparison):**

- https://openai.com/index/meet-skydive/
- https://help.openai.com/articles/20001745
- https://help.openai.com/articles/12642688
- https://openai.com/chatgpt/pricing/

**Platform APIs and protocols:**

- https://learn.microsoft.com/en-us/windows/win32/winauto/entry-uiauto-win32
- https://github.com/yinkaisheng/Python-UIAutomation-for-Windows
- https://docs.gtk.org/atspi2/
- https://developer.apple.com/documentation/applicationservices/axuielement
- https://developer.apple.com/documentation/screencapturekit
- https://github.com/BoboTiG/python-mss
- https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-sendinput
- https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.ScreenCast.html
- https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.RemoteDesktop.html
- https://github.com/ctrondlp/python-libei
- https://www.x.org/archive/current/doc/man/man1/Xvfb.1.xhtml

**Local inference and models:**

- https://github.com/ggml-org/llama.cpp/tree/master/tools/mtmd
- https://github.com/ml-explore/mlx
- https://github.com/Blaizzy/mlx-vlm
- https://onnxruntime.ai/docs/execution-providers/
- https://github.com/k2-fsa/sherpa-onnx
- https://huggingface.co/Qwen/Qwen3.5-2B
- https://huggingface.co/Qwen/Qwen3.5-4B
- https://huggingface.co/inclusionAI/UI-Venus-1.5-2B
- https://huggingface.co/Hcompany/Holo2-4B
- https://huggingface.co/microsoft/Fara1.5-4B
- https://huggingface.co/microsoft/Florence-2-large

**Provider and subscription interfaces:**

- https://code.claude.com/docs/en/legal-and-compliance
- https://code.claude.com/docs/en/headless
- https://developers.openai.com/codex/noninteractive
- https://developers.openai.com/siwc/token-sharing-open-source
- https://opencode.ai/docs/build/sdk/
