# Browser commands

## Setup

In Freefall on macOS, open Settings > Privacy and turn on Browser commands. It is off by default
and needs cloud planning.

## What the planner sees

When the browser address is unreadable, the setting lets the cloud planner process the final
request without the current page, a picture or action history. Only `answer`, `done`, `open_app`
and `open_url` run. Other actions are skipped.

## Scope

It does not expose a known private site or app, a private or incognito snapshot, or sensitive
content. Page access resumes only after `open_url` or `open_app` reaches fresh non-private
context. If the destination changes, the command stops. Action confirmations still apply.

## Errors and retry

An unreadable address asks you to check Settings > Privacy > Browser commands. A private page or
app reports only local commands. Fix the address or enable the setting, then retry.

## Research notes

In Apple Notes, place the cursor at the end of the note and clear any selection. Try
"Search the web for bread instructions and write them in this note." Research needs cloud planning in content mode, a public source and English or Spanish.
Freefall reads a source, then types the full sourced body into the focused Notes editor,
inserting at the cursor unless you request a new one.

Freefall verifies the full body in Notes. It rejects a wrong field, title-only body, number
absent from the source or unrequested new note, and asks for a correction. If verification
fails, it stops without retyping. Check the actual note before retrying.
