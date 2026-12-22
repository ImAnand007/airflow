from __future__ import annotations

import base64
from io import BytesIO

import httpx
import pytest
from PIL import Image

from runtime.axtree import Element, Snapshot
from runtime.planner import ChatBrain
from runtime.providers import registry

from tests.support.template_server import TemplateServer, streamed, without_thought

WINDOW = Element(9, "AXWindow", "canvas", "the whole window 1500 wide 800 high", frame=[100, 50, 1500, 800])
LIST = Element(4, "AXList", "list", "Files", frame=[100, 50, 300, 300])
SCREEN = Snapshot({"name": "Board"}, elements=[WINDOW, LIST])


def a_picture(width: int = 1500, height: int = 800) -> str:
    written = BytesIO()
    Image.new("RGB", (width, height)).save(written, "JPEG")

    return "data:image/jpeg;base64," + base64.b64encode(written.getvalue()).decode()


def planned(model: str, reply: str, picture: str | None) -> list[str]:
    server = TemplateServer(without_thought, [streamed(reply)])
    brain = ChatBrain("ollama", model=model)
    brain.http.close()
    brain.http = httpx.Client(transport=httpx.MockTransport(server.respond))
    brain.log_usage = False
    try:
        return [line.line() for line in brain.plan("en", "press it", SCREEN, [], picture=picture)]
    finally:
        brain.http.close()


def test_a_place_in_thousandths_of_the_picture_is_turned_into_points() -> None:
    reply = "press #9 500 250\ndrag #9 100 100 200 1000\nwait #9 0 500\n"

    assert planned("gemma4:31b", reply, a_picture()) == [
        "press #9 750 200", "drag #9 150 80 300 800", "wait #9 0 400"]


def test_earlier_views_under_the_picture_count_for_its_height() -> None:
    assert planned("gemma4:31b", "press #9 500 250\n", a_picture(height=1200)) == ["press #9 750 300"]


@pytest.mark.parametrize("reply", [
    "press #9 1200 250", "press #4 500 250", "press #9", "drag #9 #4", "press #77 500 250", "scroll down",
])
def test_a_line_that_gives_no_thousandths_stays_as_it_is(reply: str) -> None:
    assert planned("gemma4:31b", reply, a_picture()) == [reply]


def test_a_model_that_reads_the_rulers_is_believed() -> None:
    assert planned("qwen4:35b", "press #9 500 250", a_picture()) == ["press #9 500 250"]


def test_without_a_picture_there_is_nothing_to_measure_against() -> None:
    assert planned("gemma4:31b", "press #9 500 250", None) == ["press #9 500 250"]


@pytest.mark.parametrize("model", [
    "gemma4:31b", "google/gemma-4-31b-it:nitro", "hf.co/unsloth/gemma-4-31B-it-GGUF:Q4_K_M",
    "mlx-community/gemma-4-26b-a4b-it-4bit", "mistralai/mistral-5-flash",
])
def test_the_family_is_known_whoever_publishes_the_model(model: str) -> None:
    quirk = registry.quirk_for(model)

    assert quirk is not None and quirk.points_in_thousandths
