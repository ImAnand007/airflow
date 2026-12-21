from __future__ import annotations

import json

import httpx

from runtime.axtree import Element, Snapshot
from runtime.conversation import Conversation
from runtime.notebook import Notebook
from runtime.pagenote import page_note
from runtime.planner import ChatBrain, user_message
from runtime.providers.anthropic import AnthropicBrain
from runtime.request import element_counts, task_screen_text
from runtime.snapshot import Projection

CHAT_STREAM = 'data: {"choices":[{"delta":{"content":"done\\n"}}]}\n\ndata: [DONE]\n\n'
ANTHROPIC_BEGIN = ('event: message_start\ndata: {"type":"message_start","message":{"usage":{"input_tokens":5,'
                   '"output_tokens":1}}}\n\n')


def _screen(message: str) -> str:
    return message.split("<screen_data>\n", 1)[1].split("\n</screen_data>", 1)[0]


def _ids(text: str) -> list[int]:
    return [int(line.split()[0][1:]) for line in text.splitlines() if line.startswith("#")]


def _large(count: int = 300, label: str = "Row") -> Snapshot:
    elements = [Element(i, "AXButton", "button", f"{label} {i}") for i in range(1, count + 1)]
    return Snapshot(app={"name": "Docs", "bundle_id": "com.example.docs"}, window="Board", elements=elements)


def _repeated_with_invoice() -> Snapshot:
    snap = Snapshot(app={"name": "Docs", "bundle_id": "com.example.docs"}, window="Board",
                    elements=[Element(i, "AXButton", "button", "Like") for i in range(1, 301)])
    snap.elements.append(Element(301, "AXButton", "button", "Download invoice"))
    return snap


def _chat_brain(bodies: list) -> ChatBrain:
    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        return httpx.Response(200, text=CHAT_STREAM)

    brain = ChatBrain(provider="local", base_url="http://127.0.0.1")
    brain.http.close()
    brain.http = httpx.Client(transport=httpx.MockTransport(handler))
    brain.log_usage = False
    return brain


def _anthropic_stream() -> str:
    events = [ANTHROPIC_BEGIN,
              'event: content_block_delta\ndata: {"type":"content_block_delta","index":0,'
              '"delta":{"type":"text_delta","text":"done\\n"}}\n\n',
              'event: message_delta\ndata: {"type":"message_delta","delta":{"stop_reason":"end_turn"},'
              '"usage":{"output_tokens":2}}\n\n',
              'event: message_stop\ndata: {"type":"message_stop"}\n\n']
    return "".join(events)


def test_a_later_large_screen_round_is_relevance_compressed_with_the_command() -> None:
    conversation = Conversation("SYS")
    snap = _large()
    snap.elements.append(Element(301, "AXButton", "button", "Download invoice"))
    conversation.ask("en", "download the invoice", None, [], [], private=False, values=True)
    conversation.answered("done")

    conversation.ask("en", "download the invoice", snap, [], [], private=False, values=True)

    content = conversation.messages[-1]["content"]
    assert _screen(content) == task_screen_text(snap, False, True, None, "download the invoice")
    assert "#301" in _screen(content) and len(_ids(_screen(content))) <= 220


def test_a_large_screen_delta_reports_a_change_to_a_relevant_element_beyond_the_cap() -> None:
    before = _large()
    before.elements.append(Element(301, "AXButton", "button", "Download invoice"))
    after = _large()
    after.elements.append(Element(301, "AXButton", "button", "Download invoice", selected=True))
    conversation = Conversation("SYS")
    conversation.ask("en", "download the invoice", before, [], [], private=False, values=True)
    conversation.answered("press #1")

    conversation.ask("en", "download the invoice", after, [], [], private=False, values=True)

    content = conversation.messages[-1]["content"]
    assert "Since the last step" in content
    assert "#301" in content and "selected" in content


def test_a_delta_longer_than_the_compressed_full_screen_is_not_sent() -> None:
    before = Snapshot(app={"name": "Feed", "bundle_id": "com.example.feed"}, window="Board",
                      elements=[Element(i, "AXButton", "button", "Like") for i in range(1, 251)])
    after = Snapshot(app={"name": "Feed", "bundle_id": "com.example.feed"}, window="Board",
                     elements=[Element(i, "AXButton", "button", "Like") for i in range(1, 251)])
    after.elements[0].enabled = False
    conversation = Conversation("SYS")
    conversation.ask("en", "like", before, [], [], private=False, values=True)
    conversation.answered("press #1")

    conversation.ask("en", "like", after, [], [], private=False, values=True)

    content = conversation.messages[-1]["content"]
    assert "The screen now:" in content
    assert "Since the last step" not in content


def test_planner_records_the_compressed_element_count_for_a_large_screen() -> None:
    bodies = []
    brain = _chat_brain(bodies)
    try:
        list(brain.plan("en", "download the invoice", _repeated_with_invoice(), []))
    finally:
        brain.http.close()

    screen = _screen(bodies[-1]["messages"][-1]["content"])
    assert brain.last.elements_sent == len(_ids(screen)) == 3
    assert brain.last.elements_dropped == 0


def test_planner_conversation_later_full_screen_is_compressed_and_counted() -> None:
    bodies = []
    brain = _chat_brain(bodies)
    conversation = Conversation("SYS")
    try:
        list(brain.plan("en", "download the invoice", _repeated_with_invoice(), [], conversation=conversation))
        second = _large(250)
        second.elements.append(Element(301, "AXButton", "button", "Download invoice"))
        list(brain.plan("en", "download the invoice", second, [], conversation=conversation))
    finally:
        brain.http.close()

    content = bodies[-1]["messages"][-1]["content"]
    assert "The screen now:" in content
    assert brain.last.elements_sent == len(_ids(_screen(content)))
    assert "#301" in _screen(content)


def test_anthropic_planner_records_the_compressed_element_count() -> None:
    bodies = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        return httpx.Response(200, text=_anthropic_stream())

    brain = AnthropicBrain(api_key="test-key", http=httpx.Client(transport=httpx.MockTransport(handler)))
    brain.log_usage = False
    try:
        list(brain.plan("en", "download the invoice", _repeated_with_invoice(), []))
    finally:
        brain.http.close()

    screen = _screen(bodies[-1]["messages"][-1]["content"])
    assert brain.last.elements_sent == len(_ids(screen)) == 3


def test_dropping_a_page_note_after_a_large_round_sends_the_compressed_full_screen() -> None:
    conversation = Conversation("SYS")
    notebook = Notebook()
    notebook.remember(page_note("Docs", "unique alpha"), ["Docs", "unique alpha"])
    snap = _large()
    snap.elements.append(Element(301, "AXButton", "button", "Download invoice"))
    conversation.ask("en", "download the invoice", snap, [], notebook.notes(), private=False, values=True)
    conversation.answered("done")
    notebook.clear()

    conversation.ask("en", "download the invoice", snap, [], notebook.notes(), private=False, values=True)

    content = conversation.messages[-1]["content"]
    assert conversation.rounds == 1
    assert all("unique alpha" not in message["content"] for message in conversation.messages)
    assert "Front app elements" in content
    assert _screen(content) == task_screen_text(snap, False, True, None, "download the invoice")
    assert "#301" in _screen(content)


def test_large_round_honors_caps_and_keeps_pinned_focused_and_mandatory_targets() -> None:
    elements = [Element(i, "AXButton", "button", f"Row {i}") for i in range(1, 301)]
    elements += [
        Element(302, "AXButton", "button", "Close", focused=True),
        Element(303, "AXPopUpButton", "popup", "Format", selected=True),
        Element(304, "AXRow", "row", "Draft", selected=True),
        Element(305, "AXTextField", "textfield", "Search query"),
        Element(306, "AXButton", "button", "Archive release", offscreen=True),
        Element(307, "AXTab", "tab", "Notes", selected=True),
    ]
    elements += [Element(400 + i, "AXMenuItem", "menu", f"File > Command {i}", shortcut="cmd+k")
                 for i in range(1, 131)]
    elements += [Element(600, "AXMenuItem", "menu", "File > Export budget report", shortcut="cmd+b"),
                 Element(601, "AXMenuItem", "menu", "View > Show Toolbar", marked=True)]
    snap = Snapshot(app={"name": "Docs", "bundle_id": "com.example.docs"}, window="Board",
                    elements=elements, texts=[f"Line {i}" for i in range(1, 41)])
    command = "archive the release and export the budget report"

    message = user_message("en", command, snap, [], values=True)
    screen = _screen(message)
    element_lines = [line for line in screen.splitlines() if line.startswith("#")]
    window_lines = [line for line in element_lines if line.split()[1] != "menu"]
    menu_lines = [line for line in element_lines if line.split()[1] == "menu"]
    sent, dropped = element_counts(snap, False, None, command)

    assert len(window_lines) == sent <= 220 and dropped == 0
    assert len(menu_lines) <= 120
    assert {302, 303, 304, 305, 306, 307, 600, 601} <= set(_ids(screen))
    assert '#302 button "Close" focused' in screen
    assert '#304 row "Draft" selected' in screen
    assert '#307 tab "Notes" selected' in screen
    assert "Line 25" in screen and "Line 26" not in screen


def _large_board_with_repeated_like(first_id: int, extra: list[Element]) -> Snapshot:
    elements = list(extra)
    elements += [Element(first_id + i, "AXButton", "button", "Like") for i in range(300)]
    elements.append(Element(first_id + 300, "AXButton", "button", "Download invoice"))
    menu_first = first_id + 400
    elements += [Element(menu_first + i, "AXMenuItem", "menu", f"File > Command {i} " + "x" * 60,
                         shortcut="cmd+k") for i in range(120)]
    return Snapshot(app={"name": "Docs", "bundle_id": "com.example.docs"}, window="Board",
                    elements=elements, texts=[f"Visible line {i} " + "y" * 60 for i in range(25)])


def test_a_renumbered_large_screen_delta_closes_with_only_the_relevance_selected_window() -> None:
    before = _large_board_with_repeated_like(1, [])
    after = _large_board_with_repeated_like(2, [Element(1, "AXButton", "button", "New")])
    conversation = Conversation("SYS")
    conversation.ask("en", "download the invoice", before, [], [], private=False, values=True)
    conversation.answered("press #1")

    conversation.ask("en", "download the invoice", after, [], [], private=False, values=True)

    content = conversation.messages[-1]["content"]
    screen = _screen(content)
    like_lines = [line for line in screen.splitlines() if 'button "Like"' in line]
    assert "Since the last step" in content
    assert "renumbered" in screen and "Download invoice" in screen
    assert len(like_lines) <= 2


def test_negative_projection_caps_keep_every_element_and_text() -> None:
    snap = Snapshot(app={"name": "Docs", "bundle_id": "com.example.docs"}, window="Board",
                    elements=[Element(1, "AXButton", "button", "Save"),
                              Element(2, "AXMenuItem", "menu", "File > Save", shortcut="cmd+s")],
                    texts=["Alpha", "Beta"])
    projection = Projection(max_elements=-1, max_menu=-1, max_texts=-1, values=True).for_snapshot(snap)

    rendered = snap.render(projection)

    assert '#1 button "Save"' in rendered and '#2 menu "File > Save" cmd+s' in rendered
    assert "text: Alpha | Beta" in rendered
