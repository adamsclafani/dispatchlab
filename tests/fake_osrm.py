"""A fake OSRM server on localhost, for tests that must not need a real one.

Requests are recorded in ``handler.requests``. A fixed ``handler.reply`` is sent with
``handler.status``; bytes are sent as they are, anything else as JSON. Without a fixed
reply, the table service answers from :func:`road`, refuses blocks larger than
``handler.max_table`` squared as OSRM does, and has no route to or from a location
whose longitude is in ``handler.cut_off``.
"""

import json
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, ClassVar
from urllib.parse import parse_qs, urlsplit


def road(a: tuple[float, float], b: tuple[float, float]) -> tuple[float, float]:
    """The fake network's (distance, duration) from ``a`` to ``b``, both ``(lat, lon)``.

    Going north costs extra, so the matrix is not symmetric.
    """
    distance = 1e5 * (abs(a[0] - b[0]) + abs(a[1] - b[1])) + 1e4 * max(0.0, b[0] - a[0])
    return distance, distance / 10


class FakeOsrm(BaseHTTPRequestHandler):
    reply: Any = None
    status = 200
    max_table = 100
    cut_off: ClassVar[set[float]] = set()
    requests: ClassVar[list[str]] = []

    def do_GET(self) -> None:
        self.requests.append(self.path)
        if self.reply is None and self.path.startswith("/table/v1/"):
            self.send_json(*self.table())
        else:
            self.send_json(self.status, self.reply)

    def table(self) -> tuple[int, dict[str, Any]]:
        parts = urlsplit(self.path)
        points = [
            (float(lat), float(lon))
            for lon, lat in (pair.split(",") for pair in parts.path.split("/")[-1].split(";"))
        ]
        query = {key: values[0] for key, values in parse_qs(parts.query).items()}
        if query.get("annotations") != "distance,duration":
            return 400, {"code": "InvalidQuery", "message": "annotations"}
        sources = [int(i) for i in query["sources"].split(";")]
        destinations = [int(j) for j in query["destinations"].split(";")]
        if len(sources) * len(destinations) > self.max_table**2:
            return 400, {"code": "TooBig", "message": "Too many table coordinates"}
        tables: list[list[list[float | None]]] = [[], []]
        for i in sources:
            rows: list[list[float | None]] = [[], []]
            for j in destinations:
                a, b = points[i], points[j]
                blocked = i != j and (a[1] in self.cut_off or b[1] in self.cut_off)
                for row, value in zip(rows, road(a, b), strict=True):
                    row.append(None if blocked else value)
            for table, row in zip(tables, rows, strict=True):
                table.append(row)
        return 200, {"code": "Ok", "distances": tables[0], "durations": tables[1]}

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
    handler = type("Handler", (FakeOsrm,), {"requests": [], "cut_off": set()})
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
