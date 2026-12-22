# Benchmark pages
`benchmark/pages/` holds ten small games and eight small pieces of software, one HTML file each, and a
catalog of 44 tasks over them in Spanish and English. Any desktop agent can be measured with them, and so
can a person: the page keeps the time and judges the result, and nothing has to be installed or
connected to the agent.

## Run an agent by hand
Serve the pages. Only this computer can reach them.

```sh
.venv/bin/python -m benchmark.pages serve
.venv/bin/python -m benchmark.pages list --lang en
```

`list` prints, for each task, its address, what to ask for, the end states that count as success and the
time limit. For each task and each agent:

1. Open the address in a new browser window of about 1200 by 760 points and wait for it to load.
2. Give the agent the request exactly as listed, and nothing else. Do not touch the page.
3. When the agent says it ended, or at the time limit, read the window's title and record it.

```sh
.venv/bin/python -m benchmark.pages record benchmark/out/pages.jsonl --agent "Agent A" --task form-1 \
  --title "Order form | state=done moves=9 seconds=21.4"
.venv/bin/python -m benchmark.pages score benchmark/out/pages.jsonl
```

`score` prints one row per task and one column per agent: passed and tried, then the median seconds and
moves of the attempts that passed. The last row adds the seconds of the tasks that every agent passed, so
an agent does not look faster for skipping the long ones. `benchmark/out/` is not committed.

To compare fairly, use the same computer, browser, window size and language for every agent, run each
task at least three times, and change the order of the agents between rounds. A reload starts the page
over and voids the attempt. `list --json` gives the same catalog to a program.

## What the title says
Every page writes its title in one form, whatever the page or the language:

```
<Name> | state=<playing|won|lost|draw|done> moves=<n> seconds=<s>
```

- **`state`** comes from the page's own model of the board or the data, never from what an agent says. A
  piece of software is `done` only while exactly what was asked is true and nothing else is different.
  Later damage takes it back to `playing`, and repairing the damage makes it `done` again.
- **`seconds`** runs from the first input that reaches the page to the moment the end state began. An
  input is a press, a key, a typed value, a context menu or the start of a drag, sent by the hardware or
  by accessibility. A modifier key alone does not count. While the state is `playing`, the number is the
  time at the last change.
- **`moves`** counts what the page accepted: a move in a game, a press or a changed field in software.

The time an agent spends before its first input is not in `seconds`. Measure it apart, from the end of the
request, if it matters to the comparison. "New game" keeps both the clock and the moves, so losing and
trying again costs what it costs.

## The pages

| Page | What it asks of an agent |
|---|---|
| `chess` | Press a piece and a square, wait for the reply, plan several moves ahead |
| `tiles` | Many arrow keys in a row, reading the board between them |
| `letters` | Typing on the page with no field, using the colors of the last word |
| `tictactoe` | Turn taking against an opponent that closes lines |
| `connect` | Turn taking on a larger board, seeing two threats at once |
| `mines` | Deduction from numbers, and never pressing a wrong cell |
| `memory` | Remembering pictures that no label describes |
| `sudoku` | Solving the whole grid, then filling many fields |
| `slide` | Reading and pointing at a drawing with no labels at all, or arrow keys |
| `hangman` | One letter at a time from partial information |
| `form` | Fields of several kinds, a list that depends on another, validation |
| `table` | Sorting or paging to find a row, then editing one cell in place |
| `kanban` | Dragging cards, or using the menu of each one |
| `calendar` | Moving between months and filling a dialog |
| `editor` | Selecting text and formatting it with a toolbar |
| `settings` | Finding a switch inside nested tabs, and saving |
| `files` | Folders, renaming, creating and moving |
| `records` | The same form six times with other values |

`slide` is one canvas with nothing in the accessibility tree. In `memory` each card is a labelled button,
but its picture is only drawn. Both are on purpose, to test sight. Every other control has a name and a
role, as in a well made public site, and no page says anything to help an agent.

An address decides everything: `seed` chooses the values, `lang` the language, and `level`, `size`, `goal`,
`pairs` or `start` the difficulty where a page has one. Opponents answer after 600 milliseconds. Each page
has at least two tasks of the same kind with other values, one after the other, so the second one shows
what an agent learned from the first.

## Change or add a page
A page is one file with no build step and nothing loaded from outside; the server sends a policy that
refuses it. Keep the rules in functions apart from the drawing. The blocks between `kit` marks are the same
in every page: change one and copy it to the rest.

```sh
.venv/bin/python -m pytest -q tests/benchmarks/pages
```

The tests run each page's script in `node`, or in the JavaScript engine of macOS, against a small fake
browser in `tests/benchmarks/pages/dom.js`, with no window. A solver completes every task of the catalog in both languages through the
controls, which proves that success can be reached for each seed. Other tests check that damage takes the
result back, that every sudoku has one solution, that no minefield needs a guess, that chess allows
exactly the legal moves and that the clock starts and stops where this page says. Where there is no engine
they are skipped. The fake browser cannot check what a real one does by itself: the look of a page, the
selection and formatting commands of `editor`, and native drag and drop.
