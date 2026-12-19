"""Freefall lived in a terminal until now; this package is its home.

`controller` is the whole behaviour of the menu bar written without AppKit, so it can be
tested with a fake service on any machine; `menubar` is the thin PyObjC shell that draws it
(`python -m desktop.application.menubar`). Only `menubar` imports AppKit, and only inside `main()`.
"""
