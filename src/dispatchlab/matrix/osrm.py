"""Talking to an OSRM server (https://project-osrm.org) over plain HTTP.

Only the standard library is used: OSRM's services are GET requests that answer JSON.
"""

import http.client
import json
import re
import urllib.error
import urllib.request
from collections.abc import Iterable
from typing import Any
from urllib.parse import urlsplit

PROFILE_PATTERN = re.compile(r"[A-Za-z0-9_-]+")


class OsrmError(ValueError):
    """OSRM could not be reached, refused the request, or answered something unusable."""


def base_url(url: str) -> str:
    """``url`` without a trailing slash; only http and https are accepted."""
    if urlsplit(url).scheme not in ("http", "https"):
        raise ValueError(f"OSRM URL must start with http:// or https://, got {url!r}")
    return url.rstrip("/")


def check_profile(profile: str) -> str:
    if not PROFILE_PATTERN.fullmatch(profile):
        raise ValueError(f"OSRM profile must be letters, digits, '-' or '_', got {profile!r}")
    return profile


def coordinates(points: Iterable[tuple[float, float]]) -> str:
    """``(lat, lon)`` points in OSRM's ``lon,lat;lon,lat`` path form."""
    return ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in points)


def get_json(url: str, timeout: float) -> dict[str, Any]:
    """GET ``url`` and return OSRM's answer; raise :class:`OsrmError` unless it is ``Ok``.

    OSRM explains refusals (``TooBig``, ``NoSegment``, ...) in the body of a 4xx reply,
    so that body is read for the message.
    """
    server = "{0.scheme}://{0.netloc}".format(urlsplit(url))
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            body = response.read()
    except urllib.error.HTTPError as exc:
        data = _error_body(exc)
        if data is None:
            raise OsrmError(f"OSRM at {server} answered HTTP {exc.code} {exc.reason}") from exc
    except (OSError, ValueError, http.client.HTTPException) as exc:
        raise OsrmError(f"OSRM at {server} could not be reached: {exc}") from exc
    else:
        try:
            data = json.loads(body)
        except ValueError as exc:
            raise OsrmError(f"OSRM at {server} answered invalid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise OsrmError(f"OSRM at {server} answered something other than a JSON object")
    if data.get("code") != "Ok":
        code = data.get("code", "no code")
        raise OsrmError(f"OSRM at {server} refused the request: {code}: {data.get('message')}")
    return data


def _error_body(exc: urllib.error.HTTPError) -> Any:
    try:
        return json.load(exc)
    except (OSError, ValueError, http.client.HTTPException):
        return None
