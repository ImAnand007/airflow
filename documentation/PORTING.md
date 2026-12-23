# Porting Airflow to Windows and Linux

Airflow drives a Mac. Windows and Linux are not implemented and are not supported yet: the
engine (the rules, the pack parser, the listening loop, the command life cycle, the session
loop, the selector, the planner) has no business knowing the operating system, and
`runtime/host/` is the boundary where the operating system is named. This document describes
that boundary, the macOS code that still has to move behind it, and concrete steps for a
Windows host. See [ARCHITECTURE.md](ARCHITECTURE.md), [SECURITY.md](SECURITY.md) and
[LATER.md](LATER.md) for the rest of the design.

## What is in place now

- `runtime/host/base.py` defines one `typing.Protocol` per capability, with the signatures the
  engine uses today: `ScreenReader`, `Input`, `Apps`, `Browser`, `Guards`, `Pixels`, `Clipboard`,
  `Permissions`, `Secrets`, `Audio`, `Voice` and `Files` (`runtime/host/files.py`, whose
  `LocalFiles` does everything but the trash on any system; `runtime/host/macfiles.py` adds the
  Trash of macOS).
- `runtime/host/schema.py` defines the typed aggregate `Host` protocol: one property per
  capability protocol, so callers and tests can depend on a complete host instead of an untyped
  object. `runtime/host/__init__.py` re-exports `Host` and the capability protocols.
- `runtime/host/__init__.py` chooses a host by `sys.platform` with `_make(platform)`. Only
  `darwin` returns `MacHost`; any other platform raises `NotImplementedError` naming the platform
  and pointing here. `current()` and `set_host()` are typed with `Host`.
- `runtime/host/mac.py` implements every protocol as one thin adapter delegating to the existing
  macOS code. Frameworks are imported lazily, so constructing `MacHost` does not touch the Mac.
- `runtime/executor.py` accepts an optional `input_device: host.Input` for direct pointer events:
  `click`, `glide_to`, `drag` and `pointer_position`. Without it, the pointer path lazily resolves
  `host.current().input`. `Input.click` takes `button` and `settle_s`; point clicks pass
  `button="right"` for menus and `settle_s=0.0`. Keyboard and text entry (`runtime/keys.py`),
  accessibility actions, target lookup and the raw tree factory (`runtime/axtree.py:make_reader`)
  are still macOS-specific. `tests/actions/test_executor_input.py` covers the injected path.
- `runtime/host/clipboard.py` implements the macOS `Clipboard` protocol as `MacClipboard`. It
  resolves `NSPasteboard.generalPasteboard()` lazily (or takes an injected pasteboard or board
  factory), returns `None` from `get` when there is no text or the pasteboard is unreadable,
  returns `False` from `set` when the pasteboard is unavailable or rejects the write, and returns
  the pasteboard change count from `change_count` or `None` when it is unavailable or malformed;
  no method raises. `runtime/clipboard.py` keeps an explicit pasteboard argument for tests and
  otherwise delegates to the current host clipboard; its facade maps missing text to `""`, write
  failure to `False` and an unavailable revision to `None`.
- `runtime/host/crop.py` holds the shared crop geometry: `clipped_frame`, `pixel_region` and
  `crop_in_points`, with an injectable `Graphics` protocol. The default `_QuartzGraphics` and
  `blank_image` are macOS-only and import Quartz lazily; the geometry itself is platform-neutral
  and tested with fakes.
- `runtime/host/recognition.py` is the macOS window capture and OCR adapter. It holds
  `available`, `window_of`, `focused_frame`, `window_numbered`, `the_focused`, `grab`, `read_text`,
  `to_pil` and `recognize_lines`. `runtime/vision.py` re-exports the capture and OCR functions so
  existing callers keep the same public API; `runtime/vision.py` keeps the higher-level
  augmentation, pointer-model and element-placement logic.
- `runtime/host/speech.py` is the macOS `Voice` capability: `speaker()` synthesizes a short reply
  with an installed voice of the language, `audio_out()` plays 16-bit mono PCM from a realtime
  model without blocking, and `voices()` lists the installed voice languages. A host whose platform
  cannot synthesize or play returns an object whose `say` or `play` does nothing and never raises.
  `runtime/speak.py` holds the framework-free policy for what a short reply may say.
- `runtime/host/websocket.py` is the realtime transport: a portable wrapper over a platform socket
  task and session, with a one-mebibyte message cap, timeouts and explicit errors. macOS opens it
  over Foundation in `runtime/host/gemini_socket.py`. The engine (`runtime/realtime/`) depends on
  the wrapper, never on a platform socket library.
- `runtime/background/schema.py` defines the `Events` seam for process-targeted input:
  `press`, `type_text`, `click` and `wheel`, each for one pid and never the session stream. The
  macOS bridge is `runtime/background/keys.py: PidBridge`; the strategies that decide what to send
  and read the result back are portable. A background scroll moves the page with the paging keys
  aimed at the process and reads the page back through accessibility (a scroll bar, else the
  frames of the elements inside the scroll area or web area), so a platform adapter has to provide
  a process-targeted key and a readable page position.
- `runtime/pack.py` builds the language pack word tables and matching indexes from the loaded
  YAML data, and `runtime/listening.py` holds the activation, endpointer and speech-stream loop.
  Both stay free of platform imports and delegate platform work elsewhere.
- `runtime/coordinates.py` is the pure parser for pointer-model answers: `parse_point` and
  `DEFAULT_GRID`. It handles JSON objects and lists, ignores reasoning blocks, takes the centre of
  a four-number box and rejects malformed or out-of-grid answers without importing a model, image
  or platform module. `runtime/vision.py` uses it for pointer answers.
- `tests/system/test_host.py` keeps the engine clean: importing the listed engine modules in a fresh
  interpreter must not load `AppKit`, `Quartz`, `ApplicationServices`, `Foundation`, `objc`,
  `Vision`, `mlx` or `torch`. It also checks that `MacHost` covers every protocol and that the
  server starts without torch or transformers. `tests/protocol/test_host_contract.py` checks the typed
  `Host` properties, adapter signatures and the refusal of `win32` and `linux` by `_make`.
  `tests/system/test_host_clipboard.py` covers the `Clipboard` facade and `MacClipboard` with fakes and
  fresh-interpreter import checks. `tests/vision/test_crop.py` tests clipping and point-to-pixel scaling
  with a fake graphics backend, `tests/vision/test_vision.py` covers the pure coordinates parser and
  vision behavior, and `tests/benchmarks/test_quality.py` covers the portable quality summary with fakes.
  `tests/voice/test_speak_policy.py` covers the spoken-reply policy with a fake speaker,
  `tests/realtime/` covers both conversation backends over fake sockets, and
  `tests/actions/test_background_*` covers the process-targeted delivery strategies with fake ports,
  including a background scroll delivered with the paging keys and read back from the page.

A new host is a new module (`runtime/host/windows.py`, `runtime/host/linux.py`) with one adapter
per protocol and one property per protocol on the host object. Nothing in `runtime/` outside
`runtime/host/` should have to change to add a platform. The sections below list the macOS code
that still has to move behind the interface before that is true.

## Contract rules a host must keep

- **Global screen points.** A `Snapshot` / `Element.frame` is `[x, y, width, height]` in global
  logical screen points, origin at the top-left, X right and Y down. Secondary monitors can have
  negative coordinates. A host converts its native coordinates to this space at the boundary and
  never leaks native units into the engine.
- **Reads do not raise.** A failed accessibility read, capture or OCR call returns `None` or an
  empty result. A watcher whose tap or hook cannot be installed returns `False` from `start`.
- **Host values arrive in the host's own types.** An attribute read comes back as the platform's
  object, not an already converted Python string: the engine takes the raw attribute and converts
  it, so a long text is read whole past the host's cut of the converted read (`MAX_TEXT`, 200, in
  the vendored reader; `runtime/backgroundedit.py: attribute_text`), and a document address is read
  from a URL object through `absoluteString` (`runtime/binding.py`). The children of a node or a
  window list arrive as the host's own array type, walkable and countable but not necessarily a
  Python list (`runtime/background/verify.py: _children`, `runtime/targetwindow.py: window_of`,
  `runtime/liveapps.py`). `tests/actions/test_background_host_types.py` holds
  the fakes that model these types, and a new host's fakes should follow it.
- **Clipboard contract.** `Clipboard.get` returns the text as `str`, or `None` when there is no
  text or it cannot be read. `Clipboard.set` returns `True` only when the text was written and
  `False` when the pasteboard is unavailable or rejects it. `Clipboard.change_count` returns a
  non-negative integer revision, or `None` when it is unavailable, unreadable or malformed.
  `Clipboard.holds_more_than_text` returns `True` for a file, a picture or anything else that is not
  a plain text, so a paste of one is not taken for a paste of an empty clipboard. None of the calls
  raises. Paste confirmations bind that revision, not clipboard contents, into the
  approval fingerprint and refuse the paste when it is unavailable; the final revision check
  before the paste shortcut is not atomic with pasting.
- **Security fails closed.** An unknown or unreadable secure field, missing capture permission,
  unavailable guard or unknown permission state must not be treated as safe. The confirmation gate
  stays in `runtime/safety.py`; a host reports state, it never authorizes an action. See
  [SECURITY.md](SECURITY.md).
- **Existing protocols only.** A platform implements the capability protocols in
  `runtime/host/base.py` directly, with one property per protocol on a host. Do not add a second
  generic platform abstraction or a speculative capability before a real host needs it.
- **No framework at import time.** Platform libraries and model backends load on demand. Keep
  the fresh-interpreter checks in `tests/system/test_host.py` passing, and expand the checked module
  list as modules move behind the host, including `runtime.pack` and `runtime.listening`.
- **Data stays language- and platform-neutral.** New words, phrases, app identifiers, role
  mappings and shortcut names belong in `data/` keyed by language and platform, not in logic.
  Follow [CODE.md](CODE.md).

## The protocols

For each capability: what the macOS host does today, the natural equivalent on Windows and on
Linux, and what is hard about it.

| Protocol | macOS today | Windows (UI Automation) | Linux (AT-SPI2) | What is hard |
|---|---|---|---|---|
| `ScreenReader` | Accessibility (AX) through pyobjc: `AXUIElementCreateApplication`, `AXUIElementCopyAttributeValue(s)`, `AXUIElementSetAttributeValue`, `AXUIElementPerformAction`, `AXUIElementCopyElementAtPosition`, `AXIsProcessTrusted`; the front app from `NSWorkspace`/`NSRunningApplication`; the tree walk is the vendored accessibility reader | `IUIAutomation`: `ElementFromHandle`, `ElementFromPoint`, `FindAll(TreeScope_Subtree)`, `GetCurrentPropertyValue`, `InvokePattern`, `ScrollItemPattern`, `SetFocus`; the front app from `GetForegroundWindow` + `GetWindowThreadProcessId` | AT-SPI2 over D-Bus: `org.a11y.atspi.Accessible` (`GetChildren`, `GetRole`, `GetName`, `GetDescription`, `GetState`), `Component.GetExtents`/`GetAccessibleAtPoint`, `Action.DoAction`, `org.a11y.atspi.Event.*` for notifications; the front app from EWMH `_NET_ACTIVE_WINDOW` | The tree shapes differ (AX roles vs UIA control types vs AT-SPI roles) and so do the attributes that carry a label; "scroll into view" and hit-testing have different names; the AX "web area" that carries the page URL has no direct equivalent (UIA: `Document` control type plus the address bar; AT-SPI: `Document`/`Frame`); native coordinates and DPI scaling must be normalized into global points; permissions differ (Windows: UIPI blocks elevated windows; Linux: AT-SPI must be running and Wayland restricts what a client may read) |
| `Input` | Quartz `CGEvent`: `CGEventCreateKeyboardEvent`, `CGEventCreateMouseEvent`, `CGEventCreateScrollWheelEvent`, `CGEventKeyboardSetUnicodeString`, `CGEventPost`; ANSI virtual keycodes | `SendInput` with `KEYBDINPUT`/`MOUSEINPUT`; `KEYEVENTF_UNICODE` for arbitrary text; `MapVirtualKey`/`VkKeyScan` for the layout | X11 XTEST (`XTestFakeKeyEvent`, `XTestFakeButtonEvent`, `XTestFakeMotionEvent`) or `uinput` (`/dev/uinput`); `XStringToKeysym`/`XKeysymToKeycode` for keys | Keycodes are per-platform (ANSI vs VK vs keysym) and layout-independent typing needs a different mechanism on each; Wayland forbids synthetic input for unprivileged clients (uinput needs udev rules), and the compositor may ignore it; the "tag our own events" trick (`kCGEventSourceUserData`) has no equivalent on X11 (Windows does have `LLKHF_INJECTED`/`LLMHF_INJECTED`); coordinates must be converted to native physical pixels at this boundary |
| `Process-targeted input` (seam, not a `Host` protocol today) | `CGEventPostToPid` for keys, text, a click at a window point and a wheel turn, through `runtime/host/events.py` and `runtime/background/keys.py: PidBridge`; a background scroll uses the paging keys (Page Down, Page Up, Home, End) and reads the control back through accessibility (a scroll bar, else the frames of the elements inside the page) | Post a message to the target window or thread (`PostMessage`/`SendMessageTimeout`) or use UI Automation patterns and `SetFocus`; `SendInput` cannot aim at one process | AT-SPI `Action` and `Text` interfaces act on one accessible object; X11 XTEST cannot target one window, and a synthetic event goes to whatever has the pointer | Delivering a press or text without focus is the hard part on every platform; Windows messages are ignored by some modern apps, Wayland forbids synthetic input, and every delivery must be read back because a silent no-op is easy. System shortcuts must be refused, never posted |
| `Apps` | Foundation `NSFileManager`/`NSBundle` for the display name and bundle id; `.app` bundles in `/Applications`; `InfoPlist.loctable` for the localized name; `/usr/bin/open -a` to launch; `NSWorkspace.URLForApplicationToOpenURL_` for the default browser | Start Menu `.lnk` shortcuts and `HKLM\SOFTWARE\...\App Paths`; `RegisteredApplications`/`Capabilities` and `HKCU\...\UrlAssociations\http\UserChoice` for the default browser; `ShellExecuteW` to launch | freedesktop `.desktop` files in `/usr/share/applications` and `~/.local/share/applications` (`Name`, `Name[es]`, `Exec`); `xdg-open`/`gio launch` to launch; the default browser from `xdg-settings get default-web-browser` or `mimeapps.list` | The localized display name comes from a different place on each platform; launching has to cope with flatpak/snap wrappers; the default browser is a registry or association lookup, not an API |
| `Browser` | AppleScript through `osascript` (`set URL of front document to ...`), the script chosen by bundle id; `NSRunningApplication.isFinishedLaunching` to wait | No cross-browser scripting API: focus the address bar (`Ctrl+L`), type the URL, press Enter; read the address from the address bar through UIA | Same: no scripting API; drive the address bar with synthetic input; a few browsers expose D-Bus, but not reliably | macOS is the only platform with a scripting bridge for the browser; elsewhere `navigate` becomes "focus the address bar and type", which the engine can already express as `key ctrl+l` + `type`, and `front_url` needs UIA on the address bar or the window title |
| `Guards` | Quartz listen-only event taps (`CGEventTapCreate`) for the stop key, the takeover watcher and the hold key; Carbon `IsSecureEventInputEnabled`; `kCGEventSourceUserData` to recognise our own events | `SetWindowsHookEx(WH_KEYBOARD_LL/WH_MOUSE_LL)` for the watchers, `GetAsyncKeyState` for the hold key, `LLKHF_INJECTED`/`LLMHF_INJECTED` to ignore our own; secure input: no direct equivalent (closest: the UAC secure desktop, `UIA_IsPasswordPropertyId` on the focused element and the focused control's password state) | X11 `XRecord`/XInput2 raw events or `evdev` on `/dev/input/event*`; `XGrabKey` for the hold key; secure input: none (Wayland has no global grab for unprivileged clients) | Global hooks need different permissions on each platform; "ignore our own events" exists on Windows but not on X11 XTEST; Wayland blocks global input entirely, so the stop key and the hold key need a portal or a compositor plugin; if the secure-field probe cannot be asked, typing and reading must fail closed instead of assuming a field is safe |
| `Pixels` | Quartz `CGWindowListCopyWindowInfo`, `CGWindowListCreateImage`, `CGPreflightScreenCaptureAccess`, `CGRequestScreenCaptureAccess`; macOS Vision (`VNRecognizeTextRequest`) for OCR; AppKit `NSBitmapImageRep` to convert; delegated by `runtime/host/mac.py` to `runtime/host/recognition.py` | `PrintWindow`/`BitBlt`, or Windows.Graphics.Capture (WinRT), for the window image; OCR through `Windows.Media.Ocr` or Tesseract | X11 `XGetImage`/`XComposite` for the window image, or the Screenshot portal on Wayland; OCR through Tesseract | Capturing one window (not the whole screen) has a different API everywhere; Wayland needs the portal (a user prompt) and cannot capture an arbitrary window; the OCR box coordinate systems differ (Vision returns normalized boxes with the origin bottom-left, which the code flips; the host must return normalized boxes with origin top-left); scale must come from the captured image width and never from an assumed 2x factor |
| `Clipboard` | `runtime/host/clipboard.py:MacClipboard` over AppKit `NSPasteboard`, resolved lazily: `get() -> str | None`, `set(text) -> bool`, `change_count() -> int | None`, `holds_more_than_text() -> bool`; `runtime/clipboard.py` delegates to the current host | `OpenClipboard`/`GetClipboardData(CF_UNICODETEXT)`/`SetClipboardData`; `GetClipboardSequenceNumber` for `change_count` | X11 `CLIPBOARD` selection (owned by a process) or `wl-clipboard` on Wayland; no standard change count | X11's clipboard is owned by a process and lost when it exits; Wayland has no clipboard API for a background process; return `None` when no reliable revision exists |
| `Permissions` | `AXIsProcessTrusted(WithOptions)`, `CGPreflightScreenCaptureAccess`/`CGRequestScreenCaptureAccess`, `IOHIDCheckAccess`/`IOHIDRequestAccess`, `AVCaptureDevice.authorizationStatusForMediaType_`; `x-apple.systempreferences:` pane URLs | No per-app permission model for UIA or input; the microphone is governed by privacy settings (`ms-settings:privacy-microphone`), and elevation/UIPI restricts access to elevated windows | No per-app permission model for AT-SPI or input; the microphone and screen capture may go through PipeWire or a portal prompt; the settings app differs per desktop | The whole concept is macOS-specific. On Windows and Linux report True, False or None honestly (never claim a capability that cannot be checked), and have `settings_url` point to the relevant settings or portal UI |
| `Secrets` | `/usr/bin/security` (the login keychain) | Credential Manager (`CredRead`/`CredWrite`) or DPAPI | Secret Service over D-Bus (`libsecret`, `org.freedesktop.secrets`), or a file with mode 0600 | The environment-variable fallback is the same everywhere; headless Linux may have no Secret Service |
| `Audio` | `sounddevice` (PortAudio) and `soundfile`, already cross-platform; only the default device and the permission prompt are macOS-specific | WASAPI through PortAudio (the same library) | ALSA/PulseAudio through PortAudio (the same library) | Device selection and the permission prompt differ; nothing else |
| `Voice` | AVFoundation `AVSpeechSynthesizer` with an installed `AVSpeechSynthesisVoice` of the language, AppKit as a fallback, and a `sounddevice` output stream for realtime PCM | `Windows.Media.SpeechSynthesis` or SAPI for a short reply, the unlocked voice languages, and WASAPI through PortAudio for playback | Speech Dispatcher or espeak-ng for a short reply (or a local neural voice), PulseAudio/PipeWire through PortAudio for playback | Which voices are installed differs and a missing one must fall back instead of raising; rate is a per-platform scale (macOS 0 to 1), not words per minute; a reply and realtime audio must not fight for the output device; nothing spoken may leave the machine |
| Realtime transport (seam, not a `Host` protocol today) | Foundation `NSURLSessionWebSocketTask` through `runtime/host/websocket.py` and `runtime/host/gemini_socket.py`; one-mebibyte messages, binary and text frames, timeouts and close codes | The platform WebSocket client or a TLS socket; the same frame, size, timeout and close rules | The same, over the platform TLS stack and `asyncio` or a thread | Authentication headers, proxy and TLS trust, text versus binary frames, the message cap and a clean close; tests must use fake sockets and never reach the network |

## Scaling and the coordinate system

All engine geometry is in global logical points: `[x, y, width, height]`, origin at the top-left,
Y down, and negative coordinates are valid when a monitor sits left of or above the primary
display. The platform-native pixel space is a host detail.

- **Captures are in pixels, frames are in points.** On Retina, HiDPI and scaled desktops the
  captured image can be wider than the window frame in points. `runtime/host/crop.py` computes
  `scale = image_width / window_frame[2]` from the actual image and the window frame, clips the
  requested frame to the window (including negative window offsets) and only then maps it to an
  integer pixel region. Do not assume a fixed 1x or 2x factor, and do not round-trip a frame
  through pixels and back into points.
- **Validate frames at the edge.** `runtime/host/crop.py` rejects non-finite, non-positive or
  malformed frames and invalid image widths, returning `None` without calling the graphics backend.
- **OCR boxes are normalized.** `Pixels.read_text` returns `(text, [x, y, w, h])` as fractions of
  the image, origin top-left. `runtime/vision.py`, `runtime/surfacewords.py` and
  `runtime/pointwords.py` convert those fractions using the cropped frame size in points, so the
  result stays in global points. A new host must normalize its OCR backend's boxes to the same
  convention (for example, flip a bottom-left origin) before returning.
- **Pointer-model answers use a grid, not pixels.** `runtime/coordinates.py:parse_point` reads
  the model's answer on its configured grid and rejects anything outside it.
  `runtime/vision.py:point_at` resizes the picture to the window size in points before asking and
  maps the answer back through the window frame in points. Keep the ruler and grid labels in the
  same point space the answer is interpreted in.
- **Windows specifics.** Make the process per-monitor DPI aware (manifest and/or
  `SetProcessDpiAwarenessContext`), query the actual scale for the monitor that owns each window,
  and convert between UIA/input physical screen coordinates and the canonical logical points in
  the host. Mixed-DPI multi-monitor setups must be tested with fakes for at least two different
  scales and negative virtual-screen origins.
- **Linux specifics.** X11 scale settings and Wayland fractional scaling are per output or
  surface; capture portals may return an image at a different pixel size than the reported window
  extents. Keep the same `image_width / frame_width` rule and derive the point space from the
  compositor or portal metadata rather than guessing.

## Accessibility and secure fields

The engine's snapshot is a neutral tree: elements carry an id, kind, label, frame, web flag,
region and an opaque host handle. `ScreenReader` exposes front app lookup, window and menu trees,
attribute reads and writes, hit-testing, one normalized `perform` action, trust checks and a
`pump` point. The macOS implementation still walks AX through `runtime/axtree.py` and the vendored
reader; `runtime/host/mac.py` adapts that reader and performs `AXUIElementCopyElementAtPosition`
and `AXUIElementPerformAction` itself.

Moving to another platform means mapping its native accessibility model into that neutral tree,
not copying AX names into shared logic:

- **Roles and kinds.** Map UIA control types or AT-SPI roles to the engine's `Element.kind` and
  neutral role names in a platform mapping. Keep pressable roles, labels, descriptions, values,
  enabled state and secure state consistent across hosts. Keep platform-specific names such as
  `AXPress`, `InvokePattern` or AT-SPI actions behind `ScreenReader.perform` or platform data.
- **Identity and limits.** A handle is opaque to the engine, but it must stay valid long enough
  for the executor to recheck the same element before acting. Honor the reader's node, depth and
  time limits, and report empty rather than raising when a tree or attribute is unavailable.
- **Web and front-app context.** Detect the front page URL and web-area/document boundaries in
  the host: AX web areas on macOS, UIA `Document` plus the address bar on Windows, AT-SPI
  `Document`/`Frame` on Linux. The browser `front_url` method still has to handle cases the
  accessibility tree does not expose.
- **Secure fields fail closed.** Password and secure fields are detected from both the focused
  element and the system secure-input state. Never read, copy, log, prompt, capture or send a
  secure field's contents. Typing into a secure field stays behind the confirmation gate in
  `runtime/safety.py` and must not be weakened by a new host. If the secure state cannot be
  determined, treat it as unsafe: block typing or reading (or require the existing confirmation
  path where applicable) rather than returning "not secure". Do not cache a safe result across a
  focus change. The macOS implementation blocks typing if it cannot query secure input. Copy and
  cut actions (`copy`, `copy #N`, `key cmd+c` and `key cmd+x`) are refused when system secure
  input is active or unreadable, or when the target or a focused control is secure,
  credential-labelled or unreadable; literal `copy "text"` is allowed because it writes only the
  quoted text. A copy in a pinned background window is refused, without reading selected text,
  when its focused field is protected or unreadable.
- **Guards are mandatory.** The stop key, takeover watcher and hold key must be installed and
  working before execution is allowed. A failed installation or lost hook stops execution; it is
  not an optional capability. On Windows the secure desktop and UIPI restrictions must be handled
  conservatively; on Wayland global input needs a portal or compositor support and must not be
  faked.

## Modules that are operating-system-neutral today

These contain no OS call of their own and import no framework at import time. They are the
engine, and they should stay as they are:

| Module | Why it is neutral |
|---|---|
| `runtime/actions.py` | Parses action lines; pure text |
| `runtime/lang.py` | Loads language packs from `data/lang/<code>.yaml`; no platform call |
| `runtime/pack.py` | Builds pack word tables and matching indexes from `runtime/lang.py`; no platform call |
| `runtime/planner.py` | The cloud planner; network only |
| `runtime/memory.py` | Taught preferences; JSON (the default path is macOS, see below) |
| `runtime/listening.py` | Activation, endpointer and speech-stream loop; delegates to audio and `LiveCommand` |
| `runtime/live.py` | Command life cycle and action scheduling; OS actions go through `runtime/host/` |
| `runtime/fast.py` | Rules and router; reads `runtime/pack.py`, default browser through `runtime/host/` |
| `runtime/session.py` | Session loop; delegates to the executor and `runtime/host/recognition.py` |
| `runtime/service.py` | Wiring; delegates |
| `runtime/audio.py` | `sounddevice`/`soundfile` are cross-platform and loaded lazily |
| `runtime/host/base.py`, `runtime/host/schema.py`, `runtime/host/__init__.py` | The capability protocols, the typed `Host` aggregate and platform dispatch |
| `runtime/host/crop.py` | Crop geometry in global points with an injectable `Graphics` protocol; the Quartz default is macOS-only |
| `runtime/coordinates.py` | Pure pointer-answer parser and grid validation |
| `runtime/picturescreen.py` | Uses `host.Pixels` for capture; no direct platform import |
| `runtime/frames/` | Change gate, encoder, policy and cache; Pillow is imported lazily inside functions |
| `runtime/judge/`, `runtime/judging/` | Typed questions, the model clients and the local fallback; network or pure logic only |
| `runtime/providers/` | The registry, spec, discovery, generic chat brain and native Messages brain; network only |
| `runtime/background/` | Dispatch, strategies and read-back; platform events enter through the `Events` seam. A background scroll uses the paging keys and reads the page back from accessibility; the wheel fallback in `keys.py` imports Quartz lazily |
| `runtime/realtime/` | Agent, resolver, barge-in, pacing, backends and runner; the socket enters through `runtime/host/websocket.py` |
| `runtime/guide/`, `runtime/routing.py` | Request detection, the showing verbs, step numbering and activity routing; pure data and text |
| `runtime/appnotes/`, `runtime/mcp/` | App notes and the MCP server; JSON files and JSON-RPC, no platform call |
| `transcription/base.py`, `transcription/second.py` | The STT interface and the second opinion; models are loaded by the backends |
| `action/prompt.py`, `action/trigger.py` | Prompt and trigger; pure text |
| `action/prefilter.py` | Chooses MLX or torch lazily at runtime |
| `desktop/overlay/protocol.py` | The overlay wire format; pure data |

## Modules that are not neutral, and what in them is specific

| Module | What is macOS-specific |
|---|---|
| `runtime/axtree.py` | The AX tree walk, `make_reader` factory and `MacReader` (the vendored accessibility reader); `capture` sets `keep_handles` on the raw reader; live AX handles |
| `runtime/executor.py` | Pointer `click`, `glide_to`, `drag` and `pointer_position` use injected `host.Input` or lazy `host.current().input`; keyboard and text use `runtime/keys.py`, plus `AXPress`/`AXScrollToVisible`, `/usr/bin/open`, `osascript`, AppKit (`NSRunningApplication`, `NSBundle`) and direct `AXUIElement` calls for focus and hit checks |
| `runtime/keys.py` | Quartz events through `runtime/host/events.py`, Foundation lookups, ANSI virtual keycodes |
| `runtime/scroll.py` | Quartz scroll-wheel events, `AXScrollToVisible` |
| `runtime/apps.py` | Foundation `NSFileManager`/`NSBundle`, `.app` bundles, `InfoPlist.loctable` |
| `runtime/context.py` | AX attributes for the front page's URL |
| `runtime/takeover.py` | Quartz listen-only event tap |
| `runtime/stop.py` | Quartz listen-only event tap through `runtime/host/taps.py` |
| `runtime/activation.py` | Quartz event tap; the keycodes come from `data/activation.yaml` |
| `runtime/secure.py` | Carbon `IsSecureEventInputEnabled`, `defaults` for period substitution |
| `runtime/vision.py` | Pointer-model pointing, `ApplicationServices`/AX in `nameless_control_at`, AX role mapping, torch/MPS pointer backend; re-exports capture and OCR from `runtime/host/recognition.py` |
| `runtime/host/recognition.py` | Quartz window capture and image conversion, Vision OCR, AppKit bitmap conversion, and the OCR fallback helper |
| `runtime/host/speech.py` | AVFoundation and AppKit speech synthesis, the installed voice list, and `sounddevice` output |
| `runtime/host/gemini_socket.py`, `runtime/host/websocket.py` | Foundation `NSURLSessionWebSocketTask`, the Gemini Live endpoint and its API-key header |
| `runtime/background/keys.py` | `PidBridge`: keys and text through `runtime/keys.py`, a click through `runtime/host/events.py`, and a wheel event created with Quartz. A key is refused rather than posted when the app in front takes input at the hardware level |
| `runtime/host/crop.py` | Default `_QuartzGraphics` and `blank_image` use Quartz; the geometry functions are neutral |
| `runtime/permissions.py` | ApplicationServices, Quartz, IOKit, AVFoundation, the settings-pane URLs |
| `runtime/secrets.py` | `/usr/bin/security` (the keychain) |
| `runtime/safety.py` | Only `DialogConfirmer` (`osascript`); the rules themselves are data |
| `runtime/ready.py` | Only `Observer` (ApplicationServices/CoreFoundation); the wait loops are pure |
| `runtime/clipboard.py` | Delegates to `host.current().clipboard` when no pasteboard is injected; an injected pasteboard uses the AppKit method shape |
| `runtime/host/clipboard.py` | `MacClipboard`: AppKit `NSPasteboard` resolved lazily; `Clipboard` protocol adapter |
| `runtime/pixels.py` | Quartz image helpers, capture and Core Graphics crop/byte conversion |
| `runtime/mac_windows.py` | AppKit and ApplicationServices window geometry |
| `runtime/target.py`, `runtime/targetwindow.py`, `runtime/host/windowid.py` | Quartz window list and window id, `AXRaise`, screen coordinates and raw-reader `actual_front`/`running_apps` lookups |
| `runtime/layout.py` | Carbon keyboard layout and ANSI keycodes; non-darwin uses a fallback keymap |
| `runtime/surfacewords.py`, `runtime/pointwords.py` | Default window capture and OCR through `runtime/vision.py`, AX hit-testing and role attributes; crop geometry itself comes from `runtime/host/crop.py` |
| `runtime/backgroundedit.py`, `runtime/finderguard.py` | Direct `AXUIElementCopyActionNames`, `AXUIElementCopyAttributeValue`, `AXUIElementPerformAction` and `AXUIElementCopyElementAtPosition` calls with AX role rules |
| `runtime/host/mac.py`, `runtime/host/carbon.py`, `runtime/host/events.py`, `runtime/host/recognition.py`, `runtime/host/taps.py` | The macOS `Host` implementation and its helper bridges |
| `transcription/langid.py` | Foundation `NSLocale` for the system language |
| `transcription/moonshine.py`, `transcription/parakeet.py`, `transcription/whisper.py`, `transcription/cohere.py`, `transcription/packed.py`, `transcription/bias.py` | torch and MLX (Apple-only) |
| `action/mlx_selector.py`, `action/mlx_encoder.py`, `action/torch_encoder.py` | MLX (Apple-only) and the torch fallback encoder |
| `desktop/application/menubar.py`, `desktop/overlay/app.py` | AppKit |
| `clients/macos/` | Swift menu bar client, settings, overlay and setup code for macOS only |
| `tools/packaging/` | The `.app` bundle, `codesign`, `xcrun`, signing and notarization |

Several macOS pieces still have no host protocol or neutral replacement and need one before a new
host can be complete: the confirmation dialog (`runtime/safety.py:DialogConfirmer`), the
accessibility notifications (`runtime/ready.py:Observer`), the system language
(`transcription/langid.py:preferred`), period substitution
(`runtime/secure.py:period_substitution`), direct AX action and hit-test helpers
(`runtime/backgroundedit.py`, `runtime/finderguard.py`) and
window raising through AX (`runtime/target.py`). The process-targeted events seam
(`runtime/background/keys.py: PidBridge`) and the realtime socket opener
(`runtime/host/websocket.py: open_socket`) have portable contracts but no `Host` property yet; a
new host has to provide both. The secure-input contract also needs tightening for fail-closed
unknown states, as described above.

## Data files with macOS-specific values

The engine reads words and identifiers from `data/`, never from code. Some of those values are
macOS facts. They should be keyed by platform, with the neutral parts staying at the top and a
`platforms:` block holding the rest (the engine merges the block for `sys.platform`).

| File | macOS-specific values | How to key it |
|---|---|---|
| `data/fast.yaml` | `browser_bundles`, `browser_scripting` (macOS bundle ids); `browser_apps` (app names) | Move the bundle ids and the scripting kinds under `platforms.darwin`; add `platforms.win32` (exe names, no scripting) and `platforms.linux` (`.desktop` ids). `browser_apps` is the neutral fallback |
| `data/activation.yaml` | `keys.<name>.keycode` (macOS virtual keycode) and `keys.<name>.mask` (a `CGEventFlags` bit) | Key the keycode and the mask by platform (`keycode: {darwin: 61, win32: ..., linux: ...}`); the mask is macOS-only (Windows uses `VK_*`/`MOD_*`, Linux keysyms/XKB masks) |
| `data/safety.yaml` | `terminal_bundles`, `messaging_bundles` (macOS bundle ids); `ax_flags` (AX attribute names); `secure_subroles` (AX subroles); `risky_keys` (`cmd+...`) | Bundles become per-platform app identifiers (bundle id / exe name / `.desktop` id); `ax_flags` and `secure_subroles` become per-platform attribute names (UIA properties, AT-SPI roles); `risky_keys` become per-platform shortcut names (`cmd` -> `ctrl`) |
| `data/lang/<code>.yaml` | `recipes.do` holds action lines with `key cmd+n` | Resolve the shortcut token per platform (`cmd` -> `ctrl`), or have the recipe name an intent that the platform maps |
| `data/prompts/*.txt`, `data/capture_plan.yaml`, `data/eval/*` | Examples and expected action lines use macOS shortcuts such as `key cmd+n` | Resolve shortcut tokens per platform, or generate platform-specific prompt and evaluation text when porting |
| `runtime/support.py:APPLICATION_SUPPORT` (settings, memory, plans, lessons, `me.yaml`) | `~/Library/Application Support/Airflow/...`, with a legacy fallback folder still read | One path per platform (`%APPDATA%`, `$XDG_CONFIG_HOME`), behind the same helper. `runtime/models.py:_system_folder` already chooses `LOCALAPPDATA` and `XDG_DATA_HOME` for fetched models |

Other data files stay neutral, including `data/sites.yaml` (URLs), `data/scroll.yaml` (phrases),
`data/memory.yaml` (phrases), `data/app.yaml` (menu strings), `data/stt.yaml` (model names) and
`data/lang/*.yaml` apart from the shortcuts above.

## Concrete steps for Windows readiness

These are steps toward a Windows host, not a claim that Windows works. Until all of them land and
the checks pass, `_make("win32")` must continue to raise `NotImplementedError` and the docs must
say Windows is unsupported.

High-priority blockers in the current code:

- `host.current().screen` does not forward `keep_handles`, `actual_front` or `running_apps`: the
  `ScreenReader` protocol and `_MacScreenReader` omit them, while `runtime/axtree.py:capture` sets
  `keep_handles` on the raw reader and `runtime/target.py` calls `actual_front` and `running_apps`
  on it.
- `runtime/axtree.py:make_reader` still constructs the vendored macOS AX reader; there is no raw
  tree factory behind the host boundary.
- Keyboard and text input (`runtime/keys.py`), scrolling (`runtime/scroll.py`), target and AX
  handling (`runtime/target.py` and the remaining `runtime/executor.py` paths) are still
  macOS-specific.
- Spoken output, the realtime socket and process-targeted input are macOS adapters:
  `runtime/host/speech.py` (AVFoundation), `runtime/host/gemini_socket.py` and
  `runtime/host/websocket.py` (Foundation) and `runtime/background/keys.py: PidBridge`
  (`CGEventPostToPid`, Quartz wheel). The engine above them is portable and tested with fakes.
- There is no native Windows build yet: `clients/` only contains `clients/macos/`, and
  `tools/packaging/` builds the macOS app and DMG.

1. **Tighten the contract and its security invariants.** Make secure-field state able to express
   "unknown" and fail closed in `Guards` and the executor, keep `Host` typed, and add fake-host
   tests for permission status, coordinate conversion, secure-field refusal and guard failure.
   Expand `ENGINE_MODULES` in `tests/system/test_host.py` as modules become framework-free, including
   `runtime.pack` and `runtime.listening`, and keep the portable quality summary cases
   (`tests/benchmarks/test_quality.py`) in the Windows logic subset.
2. **Finish the macOS cutover behind the host.** Move `axtree`, `executor`, `keys`, `scroll`,
   `apps`, `context`, `takeover`, `stop`, `activation`, `secure`, `vision`'s pointer path,
   `permissions`, `secrets`, `service`'s reader wiring, `DialogConfirmer`, `Observer`, `langid`,
   `backgroundedit`, `finderguard`, `target` and the remaining capture and image helpers onto
   host calls. `runtime/fast.py:default_browser` and `runtime/live.py:_ensure_front` already go
   through `apps`; replace the remaining direct `Quartz`, `AXUIElement`, `osascript`,
   `/usr/bin/open` and `defaults` calls in engine paths. Add the platform blocks from the data
   table and test that `MacHost` is the only place `darwin` code is selected.
3. **Build the Windows `ScreenReader` first, in isolation.** Implement `runtime/host/windows.py`
   with UI Automation for front-window discovery, tree traversal, attributes, hit-testing,
   patterns/actions, web document detection and trust state. Implement the existing protocol
   directly with no new platform abstraction layer. Normalize roles, labels and frames into the
   existing `Snapshot` shape and keep all COM/UIA imports lazy. Test it through a fake UIA
   boundary; do not automate the real desktop in the test suite.
4. **Add Windows `Input` and coordinate conversion.** Implement `SendInput` keyboard, Unicode text,
   pointer, drag and wheel events, layout-aware key mapping and `should_stop` checks. Add
   per-monitor DPI awareness, virtual-screen origin handling and conversion between physical
   pixels and canonical logical points. Verify with fake inputs that mixed-DPI monitors and
   negative origins round-trip correctly.
5. **Port the remaining Windows capabilities.** Add `Apps` (Start Menu shortcuts, registry app
   paths and browser associations, `ShellExecuteW`), `Browser` (address-bar navigation and UIA
   address reading), `Guards` (low-level hooks, hold key, injected-event tagging and fail-closed
   secure-state checks), `Pixels` (single-window capture and local OCR, normalized top-left boxes),
   `Permissions` (honest status and settings URIs), `Secrets` (Credential Manager or DPAPI),
   `Clipboard` and `Voice` (speech synthesis, the unlocked voice languages and WASAPI playback).
   `Audio` already uses cross-platform PortAudio/soundfile flows. Add the rate mapping, the voice
   fallback and the never-raise rule of `Voice` before the live conversation uses it.
6. **Add the two portable seams for realtime and background work.** Implement a Windows socket
   opener for `runtime/host/websocket.py` (frame types, the one-mebibyte cap, timeouts and a clean
   close) and a process-targeted `Events` bridge for `runtime/background/schema.py` (keys, text, a
   click at a window point and a wheel turn for one pid, with the paging keys for a scroll), with
   UI Automation patterns preferred over messages and every delivery read back. Refuse system
   shortcuts.
7. **Replace Apple-only model paths where required.** Decide and document an approved Windows
   inference backend for the selector and speech models (for example ONNX Runtime or llama.cpp,
   with no new dependency until accepted in an issue), keep model loading lazy and local-only, and
   fail closed when weights are missing. Keep the server startable without torch or transformers.
8. **Enable the host only after the readiness gate.** Require passing contract and fake tests for
   every protocol, fail-closed safety and guard tests, coordinate and DPI tests, fresh-interpreter
   import checks, portable quality cases and a maintainer smoke test on a real Windows machine.
   Only then update `_make`, packaging and user documentation. Linux follows the same gate with
   AT-SPI2, X11/Wayland input and portal capture caveats.

## Order to port capabilities

1. **`ScreenReader` and `Input`.** Seeing and acting is the core; every other capability is
   optional next to these. Write the UIA or AT-SPI tree walk and the synthetic input, and get a
   snapshot and a click working with fakes.
2. **`Apps` and `Browser`.** Open an app and go to a page. On Windows and Linux `navigate` becomes
   "focus the address bar and type", which needs `Input` from step 1.
3. **`Guards` and secure state.** The stop key, takeover watcher, hold key and fail-closed secure
   input. The agent must not run without a way to stop it.
4. **`Pixels`.** Reading the window when the accessibility tree says almost nothing, using
   `runtime/host/crop.py` scaling and `runtime/host/recognition.py` as the macOS reference backend.
5. **`Permissions` and `Secrets`.** The app shell: report what is missing, keep the API key.
6. **`Clipboard`, `Audio` and `Voice`.** `Audio` is already cross-platform. `Clipboard` has a
   macOS adapter (`runtime/host/clipboard.py`) and a host caller (`runtime/clipboard.py`)
   implementing `get`, `set`, `change_count() -> int | None` and `holds_more_than_text() -> bool`;
   Windows and Linux still need
   implementations, returning `None` from `change_count` when no reliable revision is available.
   `Voice` needs synthesis, the installed voice languages and non-blocking playback, with a
   silent fallback instead of an exception.
7. **Process-targeted input and the realtime socket.** Implement the `Events` seam for one pid
   and the socket opener `runtime/host/websocket.py` needs, with the same read-back, refusal and
   close rules. The socket is used by the live conversation and the events seam by background
   work, and both have fakes today.
8. **Then the engine.** Replace the direct macOS calls listed above with host calls, add the
   platform blocks to the data files, and keep `tests/system/test_host.py`,
   `tests/protocol/test_host_contract.py`, `tests/vision/test_crop.py`,
   `tests/vision/test_vision.py`, `tests/voice/test_speak_policy.py`, `tests/realtime/`,
   `tests/actions/test_background_*` and the quality summary tests green.

## Profile before Rust

Do not rewrite the engine in Rust to port it. The bottlenecks measured in
[PERFORMANCE_RESEARCH.md](PERFORMANCE_RESEARCH.md) are not Python logic: Python's own share was
about 0.09 ms of logic and 6 MB of interpreter against 45-90 ms of speech decoding, about 100 ms
of selector work, accessibility answers from other apps, fixed pauses and a planner round trip of
about 465 ms. The models cost the same from any language, and the first Windows/Linux work is
choosing a portable inference backend and implementing the host protocols, not changing language.

Profile a representative Windows or Linux session stage by stage before considering a rewrite:
tree walk and snapshot, input synthesis, capture and OCR, selector, speech and planner latency,
then startup, memory and packaging. If the profile identifies a hot platform or threading path,
move that one thing behind the existing host contract (or a small native helper) and measure
again. A full Rust rewrite is justified only if profiling shows interpreter overhead, startup,
GIL contention or packaging is the real cost; it would not remove the work of mapping UI
Automation or AT-SPI, security checks or the model runtimes.
