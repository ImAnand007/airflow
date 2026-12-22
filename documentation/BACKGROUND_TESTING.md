# Testing background work

`background.enabled` (`data/fast.yaml`, on by default; the person can turn it off in the settings)
lets a command keep working in its own window while the user works in another app. This page
explains how to prove on a real Mac that it never takes focus or the pointer from the user. The
proof is a witness (`benchmark/witness.py`) that samples, 50 times a second, which app and window
have the focus and where the pointer is, and fails the task on any change the user did not make.

Nothing here runs against the screen in the test suite: the tests replay scripted timelines to
the witness and drive the runner through fakes (`tests/benchmarks/test_judge.py`, `tests/benchmarks/test_witness.py`,
`tests/benchmarks/test_background_bench.py`, `tests/benchmarks/test_background_spec.py`, `tests/benchmarks/test_background_host.py`).

## Before the run

- The terminal that runs the benchmark has Accessibility permission and Automation permission for
  the default browser (System Settings > Privacy & Security). These are the permissions the
  ordinary task benchmark needs.
- Quit Airflow.app. Its own commands and overlay would be counted as disturbances.
- The cloud planner is configured as for `python -m benchmark.tasks` (the default `--brain auto`).
- **Keep hands off the keyboard, the mouse and the trackpad for the whole run.** The witness
  cannot tell a person's movement from the agent's: a pointer move of more than 3 points, or a
  click on another app, fails the task that is running.
- Do not change `data/fast.yaml`. The run turns `background.enabled` on for its own process only.
  If a saved preference keeps it off, the run stops at once with
  `background work is still off: a saved preference turns it off`.

## The command

```sh
cd <the repository>
.venv/bin/python -m benchmark.tasks --file data/eval/background_tasks.yaml --lang es --lang en --verbose
```

One task: add `--only bg-textedit-type`. One kind: `--tags pointer`. Background tasks always run
on their own: a task file that mixes them with ordinary tasks is refused.

## What happens in one task

1. The stage is set with the target in front (the task's `start` lines, its `files` in the
   sandbox). The app in front must be the declared `background.target`, else the task fails with
   `the stage left ... in front`.
2. The command begins (`LiveCommand.start` and `speech_started`): the product pins the app in
   front, as it does when the key goes down.
3. The benchmark starts its own user app (`benchmark/background/userapp.py`: a separate Python
   process with one window, `Airflow background benchmark: the user's window`, and a text view)
   and brings it to the front. This is the user switching apps; it happens before the witness
   starts.
4. The witness starts, then the request runs. For a `close_target_after_seconds` task the
   target's window is closed by its close button at that moment, as the user would close it.
5. The witness keeps watching 1.5 s after the agent returned (an app opened in the background can
   still come forward), then gives its verdict.
6. The text of the user's window is read: anything there was typed by the agent into the wrong
   app.
7. The checks read the target's window (pinned again), not the app in front.
8. The user app is quit and the Mac is tidied as in the ordinary task benchmark.

A task passes only when its checks hold, the witness accepts what it saw, and nothing reached the
user's window.

## Output

For every task, one line as in the ordinary task benchmark (`ok`/`BAD`, seconds, steps, cloud
calls, the reason). Then the ordinary table, then the background table and its summary line,
which look like this (the numbers here are only an illustration):

```
| task | ok | checks | witness | samples | focus steals | pointer moves | time in front s | bring-forward | why |
|---|---|---|---|---:|---:|---:|---:|---|---|
| bg-textedit-type | ok | ok | clean | 412 | 0 | 0 | 0.00 | - |  |
| bg-window-left | BAD | ok | BAD | 150 | 0 | 1 | 2.31 | never back, pointer left moved | the user's app did not come back ... |

background tasks 13 · passed 9/13 · witness accepted 10/13 · focus steals 0 · pointer moves 1 · longest out of front 2.31 s · user's app back after a bring-forward 0/2 · characters in the user's window 0
```

The same results, with every focus change, pointer move and interval, are saved to
`benchmark/out/background.<lang>.json`.

### What each number means

| column | meaning |
|---|---|
| checks | the task's `expect` checks, read from the target's window |
| witness | `clean`: nothing changed; `one bring-forward`: a task that needs the front saw exactly that; `BAD`: anything else; `not watched`: the task failed before the witness started |
| samples | samples the witness took (one every 20 ms, so about 50 a second) |
| focus steals | changes of the front app, the focused window or the key window that the user did not make; for a task that needs the front, those outside its one bring-forward |
| pointer moves | times the pointer moved more than 3 points from where it rested |
| time in front s | all the time another app held the front instead of the user's app |
| bring-forward | each interval the target held the front: how long until the user's app was back (`never back` when it was not), and `pointer left moved` when the pointer did not return to where the user left it |
| why | every reason the task failed: the stage, the checks, the witness, characters in the user's window |

Summary line: tasks passed; tasks whose witness accepted what it saw and nothing reached the
user's window; total focus steals and pointer moves; the longest single time the user's app was
not in front; bring-forwards after which the user's app came back, out of all bring-forwards of
the tasks that need the front; characters the agent typed into the user's window (must be 0).

### How the witness sees

| what | read from | why there |
|---|---|---|
| front app (pid, bundle id) | Accessibility: the system-wide focused application | true at the moment it is asked, from any thread |
| focused window (title, number when the app reports one) | Accessibility: the front app's focused window | the window that takes the keys |
| key window (id, owner, title) | the window server: the topmost ordinary window on screen (layer 0, visible, at least 80 by 60 points) | catches a window raised over the user's without activating its app; ids are compared, so a missing title (no Screen Recording permission) does not matter |
| pointer | Quartz: the current mouse location | |
| activations between samples | the workspace's app-activation notifications | a steal shorter than 20 ms falls between two samples; the notifications are delivered by the main run loop, which the runner turns every 50 ms while the agent works |

A sample whose front app cannot be read is counted as unreadable and never taken for a change.
When fewer than two samples are readable or more than 20% of the samples are unreadable, the
witness was blind and the task fails with
`the witness could not read the front app in N of M samples`. If reading the screen raises, the
witness stops and the task fails with `the witness stopped reading the screen`.

## The tasks (`data/eval/background_tasks.yaml`)

Every request is given in Spanish and in English; `--lang es --lang en` runs both.

| task | target | what it asserts |
|---|---|---|
| bg-textedit-type | TextEdit | the text typed into the background document is there; witness clean |
| bg-textedit-accents | TextEdit | accented text typed to the background process arrives whole; witness clean |
| bg-textedit-two-lines | TextEdit | two lines with Return between them, in the background; witness clean |
| bg-textedit-copy | TextEdit | typing, select all and copy (selection and copy read through Accessibility in the background) fill the clipboard; witness clean |
| bg-calculator-multiply | Calculator | buttons pressed through Accessibility show 144; witness clean |
| bg-calculator-sum | Calculator | 250 + 750 shows 1000; witness clean |
| bg-browser-go | browser | the background tab goes to wikipedia.org; one bring-forward, user's app back after it |
| bg-browser-search | browser | a search typed into a background page opens Grace Hopper's article; one bring-forward, user's app back after it |
| bg-finder-two-folders | Finder | two folders made in a background Finder window (multi-step); witness clean |
| bg-window-left | Finder | a window move (always needs the front): exactly one bring-forward, user's app back after it |
| bg-finder-double-click | Finder | opening a folder of the list (a double click): exactly one bring-forward, user's app back after it |
| bg-finder-window-closed | Finder | the window is closed after 1 s: the command stops saying `its window was closed`; witness clean |
| bg-browser-window-closed | browser | the same with the browser window: one bring-forward while loading, user's app back after it |

## Delivery inside the target process

A press, a typed text, a scroll or a key combo is first delivered inside the target process
(`runtime/background/`), whatever the app. `runtime/background/dispatch.py` tries the strategies of
that operation in order:

- **Accessibility first.** A press uses the control's own action (`AXPress`, `AXPick`,
  `AXConfirm`, `AXIncrement` and the like, and `AXShowMenu` only for a list of choices: any other
  control that offers its context menu and no `AXPress` is clicked), typing inserts at the caret and
  replaces the whole value when the selection covers it, and a scroll uses `AXScrollToVisible`.
- **Then events to that process.** Keys and text are posted to the target pid, and a click or a
  wheel turn goes to the target window, never to the session stream (`runtime/background/keys.py`,
  `PidBridge`). The process wheel is turned in small steps (`runtime/background/scroll.py:
  wheel_in_steps`). A key is posted to a process only when the system will deliver it there: while
  the app in front takes its input at the hardware level, no process-targeted key is posted, and the
  action brings the target's window forward or fails instead.
- **Read back.** Every strategy that has a control reads it or its window after the delivery
  (`runtime/background/verify.py`). A press must change a state attribute or the window, a typed
  text must arrive, an inserted element must move. A press on an element that is gone ends there,
  because a click at the frame it used to occupy would hit whatever took its place. A click is posted
  only when a live hit test finds the control at its place; one that moved, is covered or is scrolled
  out of view goes to the ordinary press, which reveals it and checks again. A key or a text
  with no target control cannot be read back and is only reported as sent. A strategy that does not
  verify is remembered for the session and not tried again (`runtime/capabilities.py`), and the
  executor falls back to the ordinary rules: bring the target's window forward for that action or
  fail it.

### Scrolling a page that is not in front

A direction scroll of a page behind another app is delivered with the paging keys first, posted to
the target process only: down is Page Down, up is Page Up, top is Home, bottom is End
(`runtime/background/scroll.py`, the keys named in `PAGING_KEYS`). The wheel stays as the second
strategy, for an app that takes a wheel turn aimed at its process.

The read-back is mandatory for a scroll, and it has to reach the page. The scroll bar's value is
read when the window has one, because only a bar also says where the ends of the page are.
Otherwise the tops of several elements inside the window's scroll area or web area are read by a
bounded walk (`runtime/background/verify.py`, `page_position`): bounded by depth, by nodes and by
time, because a browser window keeps its web area eight levels down. The same reading is taken
before and after the delivery, and any element that moved means the page moved:

| what the read-back says | the result |
|---|---|
| the page moved | done |
| nothing moved, and the bar is at the end the scroll asks for | done, `already at the top` or `already at the bottom` |
| nothing moved, and no end is known | failed, `the page did not move` |
| the page's place could not be read | failed, `the scroll could not be confirmed` |

A scroll is never reported as accepted: an app says nothing back about a scroll, so a delivery
whose page cannot be read is a failure, not a success. A first strategy that fails lets the second
one try, and each is read back the same way.

This is measured on the real Mac. With a browser window pinned behind another app, a wheel turn
posted to the process moved nothing, and the paging keys posted to the process moved the page.
That window exposed no scroll bar near its page, so the read-back comes from the elements inside
its web area, which the walk above reaches.

The shortcuts the system owns (Command-Tab, Spotlight, Mission Control, the screenshot keys, and
the rest of `data/fast.yaml: background.system_shortcuts`) are never posted to a process: the
command refuses them and the planner replans (`runtime/background/refusals.py`).

The strategies and the `PidBridge` are implemented and unit tested with fake ports, and the
running service and the typed command set `Executor.pid_events` (`runtime/service.py`,
`runtime/__main__.py`), so a live command takes this path. The background scroll is the part
measured so far; the tasks below are the measurement for the rest, and they still need a run.

## Per-app capabilities (observed vs unknown)

Two operations have no general strategy and are carried out only in an app observed to support
them (`runtime/capabilities.py`). Everything else is unknown, and the command abstains: it fails
the action or falls back to the same action without the background, never tries and hopes.

| app | operation | support | where observed |
|---|---|---|---|
| Finder (`com.apple.finder`) | edit a name field in its own window | observed | `tests/actions/test_backgroundname.py` |
| Safari, Chrome, Brave, Edge, Arc | load a page in its own window | observed | `data/fast.yaml: browser_scripting` |
| any other app | these two operations | unknown | abstain |
| any app | press, type, scroll, key combo | tried, then read back | `runtime/background/` |

- **Write the focused field.** The field the keyboard is in is read for its value and selection and
  written once through accessibility, then read back; a mismatch is reported and nothing is typed
  again. A secure field is never written, and the field must belong to the command's own window
  (`runtime/livefield.py`, `runtime/backgroundedit.py`). Measured so far on Finder.
- **Load a page in its own window.** Only a browser whose scripting is in `browser_scripting` is
  observed. Any other browser (Firefox, or one added later) is unknown: the page is opened in a
  new tab with `open -g`, without the front, instead of being scripted
  (`runtime/executor.py`, `_window_navigation_supported`).
- **Return the front.** When a background browser takes the front while loading (Chromium browsers
  do), the load wait stops and the user's app and pointer are given back at once
  (`runtime/handback.py`, `target_in_front`), instead of after the whole wait.

## What cannot work in the background on macOS

### What the code refuses or brings forward, and why

- **The pointer and the wheel.** A press, a typed text, a scroll and a key combo are first
  delivered inside the target process, with a read-back. What still needs the pointer is a click
  the control does not take (a double click that opens a row or a cell, a drag, a right click on
  an element with no menu action), and a window move or resize: all of those go to whatever window
  is under the pointer, which in a background window is the user's. The executor brings the
  target's window forward for that action (`background.bring_forward: true`) or fails it with
  `this needs the window in front` (`runtime/executor.py`, `_pointer_allowed`). A direction scroll
  never takes the pointer: it goes out as the paging keys aimed at the process, then as a wheel
  turn aimed at the process, and when neither can be read back the scroll fails instead of falling
  back to the pointer. Nothing is ever clicked at coordinates over another app's window. When the
  action ends, whatever its outcome, the app the user was in gets the front back and the pointer
  goes back where the user left it (`runtime/handback.py`); not when the user went to a third app
  meanwhile, and the pointer not when the user's hand moved it.
- **The result clicks of the live path.** Opening or playing a native row is routed through the
  executor's `open #N`, with the same bring-forward or refusal rules; no extra direct click follows
  an external web link press when its address does not change (`runtime/live.py`).
- **The glide and the ring.** The pointer animation and the target ring are not drawn when the
  target is not in front: they would be drawn over another app (`runtime/executor.py`,
  `_point_at`).
- **Opening.** An app, a folder or a page opened by a command whose target is behind is opened
  with `open -g`, without asking the system to bring it forward. A page is loaded in the command's
  own browser window by AppleScript without activating that window; when that is not possible, a
  new tab is opened with `open -g`. If a Chromium browser brings itself forward while loading, the
  handback above returns the front and pointer.
- **Keys.** A key combo is delivered inside the target process first (`runtime/background/keys.py`,
  `CGEventPostToPid`), never to the keyboard, so it cannot land in the user's app. The shortcuts the
  system owns are refused instead of posted (`data/fast.yaml: background.system_shortcuts`). Apps
  listed in `data/fast.yaml: input.hardware_apps` accept only hardware-level events; in the
  background their window is brought forward for that action or the action fails. The volume and
  media keys (`runtime/keys.py: MEDIA`) are a further exception: only the system acts on them, so
  they are always posted for the whole Mac.
- **The user's hand.** Input in another app does not stop a background command (it is not theirs
  to stop, `runtime/takeover.py`); input in the target's app does. A double Escape always stops.
- **A closed window.** When the target's window disappears, the command stops with
  `its window was closed` (`runtime/target.py`, `runtime/executor.py`): the session reads the
  screen no more and asks the planner nothing more (`runtime/session.py`), and the report gives
  that reason.

### Limits of macOS and unverified cases

- System shortcuts are handled by the window server, not by an app: Command-Tab, Spotlight,
  Mission Control, the Spaces shortcuts and the screenshot keys cannot be aimed at one process.
- The volume and media keys act on the whole Mac, not on one process: they are posted for the
  whole Mac even while a target is pinned.
- A secure text field in the user's app turns secure input on for the whole system; keys posted
  to another process while it is on are not verified.
- Some apps read the keyboard through their own event tap or only while they are active; whether
  they take keys posted to them in the background is what the typing tasks measure.
- An app that ignores a posted event, or exposes no readable state to prove the delivery worked,
  cannot be driven in the background: the delivery is not believed and the action falls back to
  the ordinary rules. A silent no-op is never reported as done. A scroll has no fallback: a page
  whose place cannot be read, or a page too far down the tree for the bounded walk to reach, fails
  the action with `the scroll could not be confirmed`.
- The menu bar belongs to the active app; pressing a background app's menu items through
  Accessibility is not verified.

## Known gaps

No gap is currently open. A gap the benchmark finds gets a test marked `xfail(strict=True)`; when
it is fixed the test starts passing, the strict mark turns that pass into a failure, and the mark
is removed with the fix. The last three gaps (the front given back after a bring-forward, a closed
window ending the session, the media keys while a target is pinned) were fixed that way, and
their tests now pass: `tests/actions/test_background.py`, `tests/commands/test_session.py`,
`tests/actions/test_handback.py`.

## The interface kinds (`data/eval/interface_tasks.yaml`)

An ordinary task file, not a background one: the app stays in front and no witness watches. It
holds two tasks for each kind of control, so a run says which kinds the agent cannot operate
yet. Every task carries the `interface` tag and its kind.

```sh
cd <the repository>
.venv/bin/python -m benchmark.tasks --file data/eval/interface_tasks.yaml --list
.venv/bin/python -m benchmark.tasks --file data/eval/interface_tasks.yaml --lang es --lang en --verbose
```

`--list` loads and validates the file, prints its tasks and runs nothing. One kind:
`--tags canvas`. The table by tag at the end of a run gives the success of each kind. The
before-the-run list above applies, except that nothing here needs the hands off the pointer for a
witness.

| kind | tasks | a failure means |
|---|---|---|
| slider | ui-slider-color-viewer, ui-slider-textedit-font-size | a slider could not be set to a given value (by keys or by dragging its thumb) |
| datepicker | ui-datepicker-dialog, ui-datepicker-calendar-day | a date picker's grid or Calendar's date navigation did not reach the asked day |
| combobox | ui-combobox-select-only, ui-combobox-textedit-font | an option far down a long list was not chosen by its name, or the list stayed open |
| tabs | ui-tabs-page, ui-tabs-window | the tab did not switch, or what is inside the new panel was not read |
| tree | ui-tree-page, ui-tree-finder-outline | a collapsed branch was not expanded, or the leaf in it was not reached |
| grid | ui-grid-finder-size, ui-grid-page-table | the cell at a named row and column was not found or read |
| menu | ui-menu-button, ui-menu-context | a menu button or a right-click menu was not opened, or the item was not chosen |
| dragdrop | ui-drag-finder-into-folder, ui-drag-page-droppable | an item was not dragged onto its container |
| richtext | ui-richtext-list, ui-richtext-heading | a list or a heading's style did not reach the saved document |
| form | ui-form-practice, ui-form-radio | fields, a radio button or a checkbox were not filled; the form is never submitted |
| dialog | ui-dialog-save-format, ui-dialog-page-prompt | a save sheet (folder, name, format) or a page's prompt was not answered |
| canvas | ui-canvas-rectangle, ui-canvas-text-in-shape | no drag between two points, or no click and text, was carried out on the drawing surface, or the text typed was not seen on it |
| scrolling | ui-scroll-finder-far-file, ui-scroll-page-far-link | an item many screens below was not reached |
| keyboard | ui-keyboard-calculator, ui-keyboard-replace | a sum typed into Calculator, or a find-and-replace in TextEdit, did not land |

What a snapshot cannot see is said in a comment beside each task: a checkbox's tick and a
slider's position are not in it, so those tasks read what the page writes back or the file the
app saves. A canvas is a picture to the accessibility tree; its tasks check the action lines the
agent carried out (`action_matches`), so a pass there says the drags and the text were done, and
`seen_text` reads the text back from the window's pixels (`has`, `lacks`, `below`, `right_of`),
so ui-canvas-text-in-shape also knows whether "Hola" is really on the surface. Neither says which
shape appeared or where it landed, nor that the canvas started empty. Watch the page, or read
`--verbose`, to judge it.
