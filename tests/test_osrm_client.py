"""The shared OSRM HTTP client, against a fake OSRM server on localhost."""

import pytest

from dispatchlab.matrix.osrm import OsrmError, base_url, check_profile, coordinates, get_json
from tests.fake_osrm import CLOSED_PORT_URL, FakeOsrm

Server = tuple[str, type[FakeOsrm]]


def test_ok_answer_is_returned(osrm: Server) -> None:
    url, handler = osrm
    handler.reply = {"code": "Ok", "value": 1}
    assert get_json(url + "/x", timeout=5) == {"code": "Ok", "value": 1}
    assert handler.requests == ["/x"]


def test_refusal_in_an_error_reply_is_explained(osrm: Server) -> None:
    url, handler = osrm
    handler.status = 400
    handler.reply = {"code": "TooBig", "message": "Too many table coordinates"}
    with pytest.raises(OsrmError, match="TooBig: Too many table coordinates"):
        get_json(url + "/x", timeout=5)


def test_refusal_with_200_is_an_error(osrm: Server) -> None:
    url, handler = osrm
    handler.reply = {"code": "NoSegment", "message": "Could not find a matching segment"}
    with pytest.raises(OsrmError, match="NoSegment"):
        get_json(url + "/x", timeout=5)


def test_error_reply_without_json(osrm: Server) -> None:
    url, handler = osrm
    handler.status = 502
    handler.reply = b"<html>Bad Gateway</html>"
    with pytest.raises(OsrmError, match="answered HTTP 502"):
        get_json(url + "/x", timeout=5)


def test_ok_status_with_broken_json(osrm: Server) -> None:
    url, handler = osrm
    handler.reply = b"{"
    with pytest.raises(OsrmError, match="invalid JSON"):
        get_json(url + "/x", timeout=5)


@pytest.mark.parametrize("reply", [[1, 2], None, "Ok"])
def test_answer_must_be_an_object(osrm: Server, reply: object) -> None:
    url, handler = osrm
    handler.reply = reply
    with pytest.raises(OsrmError, match="JSON object"):
        get_json(url + "/x", timeout=5)


def test_unreachable_server() -> None:
    with pytest.raises(OsrmError, match=r"127\.0\.0\.1:9 could not be reached"):
        get_json(CLOSED_PORT_URL + "/x", timeout=1)


def test_url_and_profile_checks() -> None:
    assert base_url("http://osrm:5000/") == "http://osrm:5000"
    with pytest.raises(ValueError, match="http"):
        base_url("file:///etc/passwd")
    assert check_profile("car-fast_2") == "car-fast_2"
    with pytest.raises(ValueError, match="profile"):
        check_profile("")


def test_coordinates_are_lon_lat() -> None:
    assert coordinates([(52.3, 4.9), (52.4, 5.0)]) == "4.900000,52.300000;5.000000,52.400000"
