# Bugs found while using the app

Reports from testing the built app by voice on 18 December 2026. Each entry records the observed
behavior and the current implementation context; earlier causes were hypotheses until confirmed by a
session log (`~/Library/Logs`, `decisions.jsonl`) or a run. Add a test that fails before a fix
([AGENTS.md](../AGENTS.md), rule 11). Move an entry to "Fixed" only after the installed app reproduces
the expected result.

## Regression coverage

These are historical reports. The checks below use synthetic inputs and simulated apps. Keep a report
open until the installed app reproduces the expected result; a passing unit test does not establish a
fix for the reported environment.

| Report | Automated checks under `tests/` | Remaining check on the installed app |
|---|---|---|
| 1 | `tests/routing/test_spokencontrols.py`, `tests/routing/test_routing.py` | Full screen stays on after partial speech and a delayed update. |
| 2 | `tests/planning/test_commentdraft.py`, `tests/planning/test_answerrequest.py` | Reveal a comment editor, type the draft, read it back and leave it unpublished. |
| 3 | `tests/safety/test_targetchecks.py`, `tests/safety/test_droprisk.py` | Confirm the actual Applications destination. A missing or replaced drop target must stop the drag. |
| 4 | `tests/safety/test_targetchecks.py`, `tests/vision/test_drawn.py` | Verify both orientations. A single completed move must not be replayed. Ask where a piece is and confirm the answer abstains without visual evidence. |
| 5 | `tests/routing/test_spokencontrols.py` | Try the domain in both languages. The homophone must not open a site by itself. |
| 6 | `tests/planning/test_stalls.py` | A visible target tile stops play. A score with the same digits does not. |
| 7, 9 | `tests/routing/test_routing.py`, `tests/routing/test_spokencontrols.py` | Test a visible control, a site link and a missing target. |
| 8, 13 | `tests/safety/test_wordchoice.py`, `tests/planning/test_answerrequest.py`, `tests/actions/test_layoutkeys.py`, `tests/actions/test_keys.py` | Compare advice and action on each language of the game. Only a small bundled list of opening words is verified. |
| 10 | `tests/planning/test_stalls.py`, `tests/planning/test_progress.py`, `tests/actions/test_chain.py` | Check delayed results, cosmetic changes, a rejected action and a repeated action. |
| 11 | `tests/safety/test_interlock.py`, `tests/safety/test_keyrisk.py` | Backspace in a proven editable field differs from a destructive action. Ambiguous games still need confirmation. |
| 12 | `tests/system/test_service.py`, `tests/protocol/test_wire.py` | Confirm a text response appears in the overlay without speech. |

## Open

### 1. YouTube full screen turns on and off

- **Seen:** "go full screen" on a YouTube video sometimes enters full screen and leaves it again,
  as if the key were pressed twice.
- **Current behavior:** Full screen is a player-state request in `data/lang/<code>.yaml`
  (`fullscreen`). The key is a switch and is pressed only when the page's player is not already seen
  in that state ([DECISIONS.md](DECISIONS.md), 17 December). Partial and final transcripts are
  deduplicated, and a repeat request while a player size change is pending is a no-op
  (`runtime/live.py`). Player state labels and keys come from `data/sites.yaml`.

### 2. Writing a comment on YouTube does nothing useful

- **Seen:** Asked to write a comment on a video, it did nothing useful; what it did was unclear.
- **Current behavior:** YouTube's comment box is a placeholder that becomes an editable field only
  after it is clicked, and it sits below the fold. Drafting is guarded in
  `runtime/answerrequest.py`: focus, typing and pressing are limited to a matching comment editor or
  reveal placeholder, and hidden, offscreen, search and protected fields are rejected. Publishing a
  control whose label matches publish, post, send or submit requires a separate explicit publication
  request and still passes through the `send` confirmation in `runtime/safety.py`.

### 3. An installer's drag to Applications fails

- **Seen:** In a disk image window ("drag the icon into Applications"), it could not drag the app
  onto the Applications folder. It only expanded the window to full screen.
- **Current behavior:** The window is Finder in icon view inside a mounted disk image. Both icons are
  elements, and `drag #A #B` exists. A drop onto an installation folder is classified as `install`
  and requires confirmation (`runtime/droprisk.py`, `data/lang/<code>.yaml`:
  `installation_folders`). Offset drags are judged against every element under the destination, so a
  replaced or hidden target invalidates approval. Finder drags also verify both hit-tested endpoints
  and a single selected source (`runtime/finderguard.py`, `runtime/consent.py`).

### 4. Mac Chess app: wrong squares and "the white queen is not on the board"

- **Seen:**
  - In Chess.app, spoken pawn and move requests did not make the move. It played as if the board
    were the other way round.
  - Asked where the white queen was at the start of a game, it said the queen was not on the board.
- **Current behavior:**
  - Chess.app draws its board; the accessibility tree has no squares or pieces. Looking is off as
    shipped (`data/fast.yaml: look.enabled`), so the planner has no picture.
  - Drawn board squares are grounded from the drawn file and rank labels in
    `runtime/groundboard.py` and `runtime/pointrules.py`. Orientation must be established from
    independent labels; unknown orientation, repeated labels and points off the board are refused or
    sent to confirmation instead of being guessed.
  - For requests classified as board questions (`data/answers.yaml: board`), the evidence gate in
    `runtime/answerrequest.py` requires visible board feedback or a picture on that turn; without
    one it returns the localized no-evidence reply instead of asserting what is on the board.
    Questions that match none of the board or screen patterns still bypass this check.
  - **Future work:** aiming at a drawn square by description, from
    [RESEARCH.md](RESEARCH.md) section 14, point 3, is planned and not implemented.

### 5. "chess.com" is heard as "chef" and the site never opens

- **Seen:** A request to open chess.com was transcribed as "chef" every time.
- **Current behavior:** `data/sites.yaml` lists `chesscom` with only its domain as a spoken name, so
  the bare word "chess" is not a site trigger. `transcription/bias.py` includes the site names in
  the speech model's hot words. A misheard name is never treated as a domain: without a recognized
  domain the request falls through to the planner instead of opening a site. `runtime/proper.py`
  can restore a near-miss to a site or app name shown in the window.

### 6. "Play 2048 until there is a 128" does not stop at 128

- **Seen:** It played 2048 well and fast, but after a 128 tile appeared it kept playing until stopped
  by hand.
- **Current behavior:** `runtime/progress/goals.py` parses visible goals such as a tile number,
  counter, text, list row or control state from `data/goals.yaml`. The progress tracker in
  `runtime/progress/tracker.py` inspects the goal after each step and on the next screen, stopping
  before another action in the same reply when the goal is reached. Tile labels are matched only as
  whole labels, so a score containing the same digits does not satisfy the goal, and an unobservable
  goal is never started. With looking on, goal text can also be read from the picture
  (`runtime/progress/reading.py`). Long-task limits and goal checks also cover play loops.

### 7. "Play" on Wordle opens the Music app instead of pressing the page's Play button

- **Seen:** On Wordle, saying "play" to start the game opened the Music app. The page has a button
  labelled "Play", and it was not pressed.
- **Current behavior:** A visible control named by the request is resolved before the media rule
  through `runtime/routing.py` and `runtime/live.py`. Close and play targets in
  `data/routing.yaml` match buttons in the UI language, including localized labels. Media keys are
  used only when the front page has no matching control and, for player state lines, only when the
  page's own player control is not already in the requested state (`runtime/executor.py`). With no
  matching page control, a bare play request halts instead of opening Music.

### 8. Wordle: it types words that are not words, deletes them, and ends in "failed"

- **Seen:** Asked to start Wordle with any good word, it typed letters that made no word (the last
  was "QATRA"), deleted them, typed something else, and the request ended as failed.
- **Current behavior:**
  - Wordle has no text field: the page listens for key presses on the document and shows each letter
    in a tile. The accessibility label of each tile carries its letter and state.
  - When the keyboard is not in a text field, `runtime/executor.py` types one character per key
    event. `runtime/keys.py` resolves each character to the user's active keyboard layout, sends a
    real keydown and keyup with the character's key code, and falls back to a Unicode event only for
    unmapped characters. Text fields keep the chunked Unicode path.
  - `runtime/answerrequest.py` and `runtime/wordchoice.py` allow only a known single word of the
    game's length in the game window's language (`data/answers.yaml: wordgame`). A made-up word,
    letter-by-letter entry, clear or submit key without a validated word, and a repeated guess are
    rejected. A rejected guess is never replayed.
- **Reports covered by the same fix:**
  - Typing "autos" produced "AUTSO"; the letters arrived out of order, pointing to the typing path
    rather than word choice.
  - Typing "punta" produced "qunta"; the page received a different key code for the same character.
  - The loop from typing the same guess after a rejection is covered in entry 10.

### 9. "Click the X" opens x.com instead of closing the small window on screen

- **Seen:** While playing Wordle, a small window with an X (close) was on the page. Asking to click
  the X opened x.com.
- **Current behavior:**
  - A press verb only targets controls on the current screen. The X close control has no visible
    text, so close phrases in `data/routing.yaml` resolve to the close control of the frontmost
    dialog or overlay. A site named by its domain is opened only with an open verb, never with a
    press verb (`runtime/routing.py`, `runtime/live.py`). Links and native window close controls are
    excluded from press targets.
  - `runtime/activity.py` keeps a short-lived reference to the last named visible web button on the
    same non-private page, so follow-up requests such as "click the same button" can reacquire it
    without stale element IDs.
  - **Future work:** a broader ongoing-activity state for the selector and planner (current app and
    page, recent requests, an ongoing task such as playing Wordle) is not implemented. The current
    activity memory covers only the previous named button for 20 seconds.

### 10. A planned task repeats a step that has no effect and does not look at the result

- **Seen:** After a typed word was rejected (entry 8), the planner wrote the same thing again and
  again. It did not delete the row and did not read the page's message.
- **Current behavior:** `runtime/progress/tracker.py` records whether the screen changed after each
  step, reports "nothing changed" or the visible change in the planner history without copying page
  content, detects cycles with periods 1 to 3, recognizes explicit rejection messages from
  `data/goals.yaml`, and challenges a `done` after an unchanged step. `runtime/longtask.py:
  is_looping` remains a backstop for identical repeated lines on an unchanged screen. The design
  background is in [RESEARCH.md](RESEARCH.md) section 14, point 1.

### 11. "Erase the letters" in a game asks "Are you sure you want to delete?"

- **Seen:** In Wordle, asking to delete typed letters showed the confirmation "Delete this?" Nothing
  was at risk: it was a few letters in a game.
- **Current behavior:** `runtime/safety.py` (`_erase`) treats a plain delete, backspace or
  forwarddelete as a text correction only when the focused element is a proven enabled, editable
  text field with no selected rows. It still asks for confirmation in all other cases: an unknown
  focus, selected rows, modified erase shortcuts such as `cmd+delete`, protected or secure fields,
  terminals, destructive controls, and ambiguous games. `runtime/executor.py: _with_the_focus` reads
  the focus for Enter judgments. The gate talks only about the actual effect and still fails closed
  when focus cannot be read.

### 12. It answers out loud. It must never speak: answers go as text on the screen

- **Seen:** Answers were read aloud.
- **Requirement:** Freefall does not speak. Every answer, refusal or message to the user is text on
  the screen (the overlay), and nothing else.
- **Current behavior:** The speech path and the `speak_answers` setting have been removed. The wire
  schema omits voice output (`runtime/wire.py`), `runtime/service.py` sends answers to
  `desktop/overlay/client.py` and to the client event stream, and `runtime/server.py` forwards them
  as `wire.Answer`. `desktop/overlay/protocol.py` defines `Answer` with a display duration.

### 13. "Recommend me a word" in Wordle does nothing, or says it cannot

- **Seen:** With the game's coloured letters on screen (green, yellow), asking for a recommended next
  word did nothing or answered that it could not recommend.
- **Current behavior:** Tile feedback is read from the game's accessibility labels, and
  `runtime/wordchoice.py` recognizes advice requests from the language pack (`advice` in
  `data/answers.yaml`). `runtime/answerrequest.py` routes advice to the answer path rather than the
  selector and forbids typing or pressing controls; `runtime/answerevidence.py` accepts a single
  word as advice when the request asks for one, while still requiring board feedback, colours or a
  picture for other board claims. The answer is returned as text on the overlay as in entry 12.

## Fixed

Nothing yet. Entries move here once verified in the installed app.
