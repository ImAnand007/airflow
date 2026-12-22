import io
from email.message import Message

import pytest

from benchmark.pages.catalog import FOLDER
from benchmark.pages.server import HOST, PageHandler


class _Request(PageHandler):
    def __init__(self, path: str) -> None:
        self.path = path
        self.command = "GET"
        self.request_version = "HTTP/1.1"
        self.requestline = f"GET {path} HTTP/1.1"
        self.client_address = (HOST, 0)
        self.headers = Message()
        self.wfile = io.BytesIO()


def _answer(path: str) -> tuple[bytes, bytes]:
    request = _Request(path)
    request.do_GET()
    head, _, body = request.wfile.getvalue().partition(b"\r\n\r\n")
    return head, body


def test_a_page_is_served_with_its_parameters_and_cannot_load_anything() -> None:
    head, body = _answer("/slide.html?seed=2&lang=es")

    assert head.startswith(b"HTTP/1.0 200")
    assert b"default-src 'none'" in head
    assert body == (FOLDER / "slide.html").read_bytes()


@pytest.mark.parametrize("path", ["/", "/server.py", "/tasks.yaml", "/../run.py", "/..%2frun.py", "//etc/passwd"])
def test_nothing_else_is_served(path: str) -> None:
    head, _ = _answer(path)

    assert head.startswith(b"HTTP/1.0 404")
