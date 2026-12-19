# Sight pages

Pages whose whole interface is drawn on one full-window `<canvas>`: nothing in them carries a name
in the accessibility tree, so the only way to use them is to look at them and act on a point. They
back the `sight` task set in `data/eval/sight_tasks.yaml`, which is served from here.

Each page is one self-contained HTML file: no framework, no external resource, one `<canvas>`, and
no button, link or labelled field. Text on a page is drawn with `fillText`, so it is a picture too.

## Serve them

```
python3 -m http.server 4174 --bind 127.0.0.1 --directory benchmark/sight
```

Then run the set against the real Mac (the pages are the only thing here that needs a browser):

```
python -m benchmark.tasks --file data/eval/sight_tasks.yaml --lang es --lang en --verbose
```

## What each page draws

- `buttons.html`: four labelled buttons (Start, Pause, Reset, Help).
- `icons.html`: five icon-only shapes with no text (red circle, green triangle, blue square,
  yellow star, black cross).
- `drag.html`: a filled box and a dashed drop zone; dropping the box inside the zone counts.
- `form.html`: a drawn text field with a label and a drawn OK button. A hidden real `<input>`
  (`aria-hidden`, no label, `pointer-events: none`) takes the focus when the field is clicked, so
  typed keys arrive, and its value is drawn back into the field.
- `appear.html`: an empty canvas on which a big button labelled "Now" appears after a delay.
- `slider.html`: a horizontal slider whose knob is dragged between 0 and 100, its value drawn as a
  number above the track.
- `list.html`: eight rows, each a fruit name and a number; the clicked row is highlighted.
- `toggle.html`: three switches labelled Wi-Fi, Sound and Dark mode, each flipping when clicked.
- `menu.html`: a menu bar with File and View; a click on a title draws its dropdown, a click on
  an item chooses it, a click anywhere else closes it.
- `grid.html`: a 4 by 4 grid of numbered tiles, a few of them red, green or blue.
- `doubleclick.html`: three file icons (notas, fotos, informe); one click selects, two open.

## How a page answers

A page writes what happened into its own address as a hash with `history.replaceState`, and into
`document.title`, so a check reads the address of the page in front:

- `#clicked=<target>` for a button or a shape, `#clicked=nothing` for a click that hit no target.
- `#dropped=yes` or `#dropped=no` after the box is released.
- `#typed=<text>&ok=yes` after OK is pressed.
- `#appeared=<ms>&clicked=<ms>` on `appear.html`, in milliseconds since the page loaded.
- `#value=<0-100>` on `slider.html` when the knob is released.
- `#row=<word>` on `list.html` for the row clicked last.
- `#wifi=<on|off>&sound=<on|off>&dark=<on|off>` on `toggle.html`, all three after every click.
- `#chose=<item>` on `menu.html` when an item is clicked, a space written as a hyphen
  (`#chose=Zoom-in`); opening or closing a dropdown reports nothing.
- `#tile=<number>&colour=<red|green|blue|grey>` on `grid.html`.
- `#selected=<name>` on `doubleclick.html` for one click, `#opened=<name>` for a double click
  (the click's `detail`, or two clicks within 400 ms at the same place).

## Seeds and delays

Positions come from `?seed=N`, so they cannot be memorised: a different seed moves the targets.
`appear.html` also takes `?after=<ms>`, how long before its button shows. The seed also sets
the slider's starting value, the order of the list, the switches' order and starting states, the
grid's numbers and colours and the files' order; `slider.html` takes `?want=<n>` only to show it
in its title. The canvas is always at least 1000 by 600 CSS pixels, redrawn every frame, on a
white background.
