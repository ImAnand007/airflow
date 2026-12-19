"""The on-screen layer: a click-through, capture-invisible helper process that shows the
live transcript and rings the element the agent is about to touch.

`protocol` is the wire format and `client` is the runtime's side of it; both are safe to
import anywhere. `app` is the helper itself (`python -m desktop.overlay.app`), imports AppKit and
must only run on the main thread of its own process.
"""
