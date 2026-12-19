"""The local selector reads exactly the text its weights were trained on.

A fine-tuned model is its weights plus its prompt: reword the prompt and the weights answer
worse, or (as happened on 17 Dec 2026) the selector does not even load, while every other test
stays green because none of them runs the real model. Change these only with a training run.
"""
import hashlib
import os

from runtime.axtree import ROOT, Element, Snapshot
from action import prompt as SP

TRAINED_SYSTEM_SHA256 = "1be11ecd661d33abc2dc842f13006e3cfc197d7688f21144442a74f326b34f04"


def _snap():
    return Snapshot(app={"name": "Notes"}, window="All notes", elements=[
        Element(id=1, role="AXButton", kind="button", label="New note"),
        Element(id=2, role="AXTextField", kind="textfield", label="Search", focused=True),
        Element(id=3, role="AXMenuItem", kind="menu", label="File > Print", shortcut="cmd+p")])


def test_the_system_prompt_is_the_trained_one():
    with open(os.path.join(ROOT, "data", "prompts", "selector.txt"), encoding="utf-8") as f:
        assert hashlib.sha256(f.read().encode()).hexdigest() == TRAINED_SYSTEM_SHA256


def test_the_user_text_is_the_trained_layout():
    text = SP.user_text(_snap(), [1, 2, 3], "en", "print this", ["press #1"])
    assert text == ('Elements:\napp "Notes" window "All notes"\n#1 button "New note"\n#2 textfield "Search" focused\n'
                    '#3 menu "File > Print" cmd+p\n\nDone: press #1\nLanguage: en\nCommand: print this')
    assert SP.user_text(None, [], "es", "hola", []) == "Elements:\n(none)\n\nDone: -\nLanguage: es\nCommand: hola"


def test_the_part_the_selector_caches_is_still_found():
    # action/mlx_selector.py keeps the prompt up to "Elements:" in the model's cache.
    assert "Elements:" in SP.user_text(_snap(), [1], "en", "x", [])
