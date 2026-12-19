"""OSRM road geometry against a fake OSRM server on localhost."""

import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, ClassVar

import pytest

pytest.importorskip("folium")

from dispatchlab.viz.osrm import OsrmGeometry


class FakeOsrm(BaseHTTPRequestHandler):
    reply: Any = None
    status = 200
    requests: ClassVar[list[str]] = []

    def do_GET(self) -> None:
        self.requests.append(self.path)
        body = json.dumps(self.reply).encode()
        self.send_response(self.status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:
        pass


@pytest.fixture
def osrm() -> Iterator[tuple[str, type[FakeOsrm]]]:
    handler = type("Handler", (FakeOsrm,), {"requests": [], "status": 200})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}", handler
    server.shutdown()
    server.server_close()


def test_route_geometry_follows_the_roads(osrm: tuple[str, type[FakeOsrm]]) -> None:
    url, handler = osrm
    handler.reply = {
        "code": "Ok",
        "routes": [
            {
                "geometry": {
                    "type": "LineString",
                    "coordinates": [[4.9, 52.3], [4.95, 52.31], [5.0, 52.4]],
                }
            }
        ],
    }
    geometry = OsrmGeometry(url + "/")
    path = geometry.path([(52.3, 4.9), (52.4, 5.0)])
    assert path == [(52.3, 4.9), (52.31, 4.95), (52.4, 5.0)]
    assert handler.requests == [
        "/route/v1/driving/4.900000,52.300000;5.000000,52.400000"
        "?overview=full&geometries=geojson&steps=false"
    ]
    assert geometry.failures == 0


def test_osrm_error_falls_back_to_straight_lines(osrm: tuple[str, type[FakeOsrm]]) -> None:
    url, handler = osrm
    handler.reply = {"code": "NoRoute", "message": "Impossible route between points"}
    handler.status = 400
    geometry = OsrmGeometry(url)
    points = [(52.3, 4.9), (52.4, 5.0)]
    assert geometry.path(points) == points
    handler.status = 200
    assert geometry.path(points) == points
    assert geometry.failures == 2


def test_unreachable_server_falls_back(osrm: tuple[str, type[FakeOsrm]]) -> None:
    url, _ = osrm
    geometry = OsrmGeometry(url.rsplit(":", 1)[0] + ":9", timeout=1)
    points = [(52.3, 4.9), (52.4, 5.0)]
    assert geometry.path(points) == points
    assert geometry.failures == 1


def test_single_point_needs_no_request() -> None:
    assert OsrmGeometry("http://unused").path([(1.0, 2.0)]) == [(1.0, 2.0)]


def test_only_http_urls() -> None:
    with pytest.raises(ValueError, match="http"):
        OsrmGeometry("file:///etc/passwd")
