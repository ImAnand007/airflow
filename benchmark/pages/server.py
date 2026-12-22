from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from benchmark.pages.catalog import FOLDER, page_names

HOST = "127.0.0.1"
DEFAULT_PORT = 4175
# The pages must stay self-contained: the browser refuses anything they would load from elsewhere.
SECURITY_POLICY = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:"


class PageHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        """Answer with one page of the folder, and with nothing else."""
        name = urlsplit(self.path).path.strip("/").removesuffix(".html")
        if name not in page_names():
            self.send_error(HTTPStatus.NOT_FOUND)
            return

        content = (FOLDER / f"{name}.html").read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Content-Security-Policy", SECURITY_POLICY)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(content)


def make_server(port: int = DEFAULT_PORT) -> ThreadingHTTPServer:
    """A server of the pages that only this computer can reach.

    Args:
        port: Where to listen, or 0 for any free port.

    Returns:
        The server, bound and not yet serving.
    """
    return ThreadingHTTPServer((HOST, port), PageHandler)
