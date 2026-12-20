"""A fake OSRM server on localhost, for tests that must not need a real one.

Requests are recorded in ``handler.requests``. A fixed ``handler.reply`` is sent with
``handler.status``; bytes are sent as they are, anything else as JSON.
"""

import json
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, ClassVar


class FakeOsrm(BaseHTTPRequestHandler):
    reply: Any = None
    status = 200
    requests: ClassVar[list[str]] = []

    def do_GET(self) -> None:
        self.requests.append(self.path)
        self.send_json(self.status, self.reply)

    def send_json(self, status: int, reply: Any) -> None:
        body = reply if isinstance(reply, bytes) else json.dumps(reply).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:
        pass


@contextmanager
def serve() -> Iterator[tuple[str, type[FakeOsrm]]]:
    """Run a fresh fake server; yield its URL and its handler class to configure."""
    handler = type("Handler", (FakeOsrm,), {"requests": [], "status": 200})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}", handler
    finally:
        server.shutdown()
        server.server_close()


CLOSED_PORT_URL = "http://127.0.0.1:9"
"""Nothing listens on the discard port, so connections are refused at once."""
