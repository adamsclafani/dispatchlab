"""The OSRM matrix provider against a fake OSRM server on localhost."""

from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import numpy as np
import pytest

from dispatchlab.instance import Instance
from dispatchlab.matrix import CachedProvider, OsrmError, OsrmProvider
from dispatchlab.models import Location, PlanarLocation, Problem
from tests.fake_osrm import CLOSED_PORT_URL, FakeOsrm, road

Server = tuple[str, type[FakeOsrm]]


def points(n: int) -> list[Location]:
    return [Location(lat=52.3 + 0.001 * i, lon=4.9 + 0.002 * (i % 3)) for i in range(n)]


def expected(locations: list[Location]) -> tuple[np.ndarray, np.ndarray]:
    pairs = [[road(a.coords(), b.coords()) for b in locations] for a in locations]
    table = np.array(pairs)
    return table[..., 0], table[..., 1]


def test_one_request_for_a_small_matrix(osrm: Server) -> None:
    url, handler = osrm
    locations = points(3)
    matrix = OsrmProvider(url + "/").build(locations)
    distance, duration = expected(locations)
    np.testing.assert_allclose(matrix.distance, distance)
    np.testing.assert_allclose(matrix.duration, duration)
    assert not np.allclose(matrix.distance, matrix.distance.T)
    assert handler.requests == [
        "/table/v1/driving/4.900000,52.300000;4.902000,52.301000;4.904000,52.302000"
        "?sources=0;1;2&destinations=0;1;2&annotations=distance,duration"
    ]


def test_large_matrices_are_requested_in_blocks(osrm: Server) -> None:
    url, handler = osrm
    handler.max_table = 3
    locations = points(8)
    matrix = OsrmProvider(url, chunk_size=3).build(locations)
    distance, duration = expected(locations)
    np.testing.assert_allclose(matrix.distance, distance)
    np.testing.assert_allclose(matrix.duration, duration)

    assert len(handler.requests) == 9  # blocks of 3, 3 and 2, both ways
    for path in handler.requests:
        parts = urlsplit(path)
        sent = parts.path.split("/")[-1].split(";")
        query = parse_qs(parts.query)
        sources = query["sources"][0].split(";")
        destinations = query["destinations"][0].split(";")
        assert len(sources) <= 3
        assert len(destinations) <= 3
        # Only the block's own locations are sent.
        assert len(sent) == len(set(sources) | set(destinations))


def test_block_too_big_for_the_server_is_explained(osrm: Server) -> None:
    url, handler = osrm
    handler.max_table = 2
    with pytest.raises(OsrmError, match="TooBig"):
        OsrmProvider(url, chunk_size=3).build(points(4))


def test_unreachable_pairs_are_an_error(osrm: Server) -> None:
    url, handler = osrm
    locations = points(4)
    handler.cut_off = {locations[2].lon}
    with pytest.raises(OsrmError) as excinfo:
        OsrmProvider(url).build(locations)
    message = str(excinfo.value)
    # Location 2 is the only one at its longitude: 3 pairs from it and 3 to it.
    assert "no route for 6 of 16 location pairs" in message
    assert "location 0 (lat 52.300000, lon 4.900000) to location 2" in message


def test_error_answer_is_explained(osrm: Server) -> None:
    url, handler = osrm
    handler.status = 400
    handler.reply = {"code": "InvalidUrl", "message": "URL string malformed"}
    with pytest.raises(OsrmError, match="InvalidUrl: URL string malformed"):
        OsrmProvider(url).build(points(2))


@pytest.mark.parametrize(
    "reply",
    [
        {"code": "Ok"},
        {"code": "Ok", "distances": [[0]], "durations": [[0]]},
        {"code": "Ok", "distances": "x", "durations": [[0, 1], [1, 0]]},
        {"code": "Ok", "distances": [[0, 1], [1, 0]], "durations": [[0, "x"], [1, 0]]},
    ],
)
def test_malformed_table_is_an_error(osrm: Server, reply: object) -> None:
    url, handler = osrm
    handler.reply = reply
    with pytest.raises(OsrmError, match="table"):
        OsrmProvider(url).build(points(2))


def test_unreachable_server() -> None:
    with pytest.raises(OsrmError, match="could not be reached"):
        OsrmProvider(CLOSED_PORT_URL, timeout=1).build(points(2))


def test_no_request_below_two_locations() -> None:
    provider = OsrmProvider(CLOSED_PORT_URL)
    assert provider.build([]).size == 0
    one = provider.build(points(1))
    assert one.distance.tolist() == [[0.0]]
    assert one.duration.tolist() == [[0.0]]


def test_planar_locations_are_refused() -> None:
    with pytest.raises(ValueError, match="lat/lon"):
        OsrmProvider(CLOSED_PORT_URL).build([PlanarLocation(x=0, y=0)] * 2)


def test_settings_are_checked() -> None:
    with pytest.raises(ValueError, match="http"):
        OsrmProvider("localhost:5000")
    with pytest.raises(ValueError, match="profile"):
        OsrmProvider("http://osrm", profile="car?x=1")
    with pytest.raises(ValueError, match="chunk_size"):
        OsrmProvider("http://osrm", chunk_size=0)
    with pytest.raises(ValueError, match="timeout"):
        OsrmProvider("http://osrm", timeout=0)


def test_cache_key_names_the_server_and_profile() -> None:
    assert OsrmProvider("http://osrm:5000/").cache_key() == (
        "osrm/v1/url=http://osrm:5000/profile=driving"
    )
    assert OsrmProvider("http://osrm:5000", profile="bike").cache_key() != (
        OsrmProvider("http://other:5000", profile="bike").cache_key()
    )
    # Chunking changes the requests, not the numbers.
    assert OsrmProvider("http://osrm", chunk_size=10).cache_key() == (
        OsrmProvider("http://osrm").cache_key()
    )


def test_cached_provider_asks_once(osrm: Server, tmp_path: Path) -> None:
    url, handler = osrm
    cached = CachedProvider(OsrmProvider(url), tmp_path)
    first = cached.build(points(3))
    second = cached.build(points(3))
    assert len(handler.requests) == 1
    np.testing.assert_array_equal(first.duration, second.duration)


def test_instance_with_road_times(osrm: Server, tiny_problem: Problem) -> None:
    url, _ = osrm
    instance = Instance.build(tiny_problem, OsrmProvider(url))
    a, b = instance.nodes.locations[:2]
    np.testing.assert_allclose(instance.matrix.duration[0, 1], road(a.coords(), b.coords())[1])
