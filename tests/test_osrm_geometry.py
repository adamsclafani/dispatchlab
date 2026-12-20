"""OSRM road geometry against a fake OSRM server on localhost."""

import pytest

pytest.importorskip("folium")

from dispatchlab.viz.osrm import OsrmGeometry
from tests.fake_osrm import CLOSED_PORT_URL, FakeOsrm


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


def test_unreachable_server_falls_back() -> None:
    geometry = OsrmGeometry(CLOSED_PORT_URL, timeout=1)
    points = [(52.3, 4.9), (52.4, 5.0)]
    assert geometry.path(points) == points
    assert geometry.failures == 1


def test_single_point_needs_no_request() -> None:
    assert OsrmGeometry("http://unused").path([(1.0, 2.0)]) == [(1.0, 2.0)]


def test_only_http_urls() -> None:
    with pytest.raises(ValueError, match="http"):
        OsrmGeometry("file:///etc/passwd")


def test_profile_must_be_a_name() -> None:
    with pytest.raises(ValueError, match="profile"):
        OsrmGeometry("http://unused", profile="driving/../x")
