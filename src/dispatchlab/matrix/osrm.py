"""Road-network travel matrices from an OSRM server (https://project-osrm.org).

Only the standard library is used: OSRM's services are GET requests that answer JSON.
"""

import http.client
import json
import re
import urllib.error
import urllib.request
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import numpy as np

from dispatchlab.matrix.base import FloatMatrix, TravelMatrix
from dispatchlab.models import AnyLocation, Location

PROFILE_PATTERN = re.compile(r"[A-Za-z0-9_-]+")


@dataclass(frozen=True)
class OsrmProvider:
    """Road distances (meters) and driving times (seconds) from OSRM's table service.

    Large matrices are requested in blocks of at most ``chunk_size`` sources by
    ``chunk_size`` destinations, which matches ``osrm-routed``'s default
    ``--max-table-size 100``; raise both together for fewer, larger requests. OSRM snaps
    every location to the nearest road it knows. A pair with no route between them,
    usually because a location snapped to a road cut off from the rest of the network,
    is an :class:`OsrmError`: solvers need every travel time.

    :meth:`cache_key` cannot see the server's road data: clear a :class:`CachedProvider`
    cache after the server's data changes.
    """

    url: str
    profile: str = "driving"
    chunk_size: int = 100
    timeout: float = 30.0
    """Seconds per request."""

    def __post_init__(self) -> None:
        object.__setattr__(self, "url", base_url(self.url))
        check_profile(self.profile)
        if self.chunk_size < 1:
            raise ValueError("chunk_size must be at least 1")
        if not self.timeout > 0:
            raise ValueError("timeout must be positive")

    def build(self, locations: Sequence[AnyLocation]) -> TravelMatrix:
        points = _lat_lon(locations)
        n = len(points)
        distance = np.zeros((n, n))
        duration = np.zeros((n, n))
        if n > 1:
            size = self.chunk_size
            blocks = [range(start, min(start + size, n)) for start in range(0, n, size)]
            for sources in blocks:
                for destinations in blocks:
                    self._fill(points, sources, destinations, distance, duration)
        _check_routes(points, distance, duration)
        return TravelMatrix(distance=distance, duration=duration)

    def cache_key(self) -> str:
        return f"osrm/v1/url={self.url}/profile={self.profile}"

    def _fill(
        self,
        points: Sequence[tuple[float, float]],
        sources: range,
        destinations: range,
        distance: FloatMatrix,
        duration: FloatMatrix,
    ) -> None:
        """Request one block and copy it in place. Only the block's own locations are
        sent: the sources, then the destinations unless they are the same."""
        same = sources == destinations
        coords = [points[i] for i in sources]
        if not same:
            coords += [points[j] for j in destinations]
        first_destination = 0 if same else len(sources)
        source_ids = ";".join(str(i) for i in range(len(sources)))
        destination_ids = ";".join(str(first_destination + j) for j in range(len(destinations)))
        url = (
            f"{self.url}/table/v1/{self.profile}/{coordinates(coords)}"
            f"?sources={source_ids}&destinations={destination_ids}"
            "&annotations=distance,duration"
        )
        data = get_json(url, self.timeout)
        block = (slice(sources.start, sources.stop), slice(destinations.start, destinations.stop))
        shape = (len(sources), len(destinations))
        distance[block] = _table(data, "distances", shape)
        duration[block] = _table(data, "durations", shape)


def _lat_lon(locations: Sequence[AnyLocation]) -> list[tuple[float, float]]:
    if not all(isinstance(loc, Location) for loc in locations):
        raise ValueError("OSRM needs lat/lon locations; use EuclideanProvider for x/y")
    return [loc.coords() for loc in locations]


def _table(data: dict[str, Any], key: str, shape: tuple[int, int]) -> FloatMatrix:
    """One of OSRM's tables as floats, with ``nan`` where OSRM answered ``null``."""
    try:
        values = np.array(data[key], dtype=np.float64)
    except (KeyError, TypeError, ValueError) as exc:
        raise OsrmError(f"OSRM's table answer has no usable {key!r}: {exc}") from exc
    if values.shape != shape:
        raise OsrmError(f"OSRM's {key!r} table has shape {values.shape}, expected {shape}")
    return values


def _check_routes(
    points: Sequence[tuple[float, float]], distance: FloatMatrix, duration: FloatMatrix
) -> None:
    missing = np.argwhere(np.isnan(distance) | np.isnan(duration))
    if missing.size == 0:
        return
    examples = "; ".join(
        f"{_where(points, i)} to {_where(points, j)}" for i, j in missing[:3].tolist()
    )
    raise OsrmError(
        f"OSRM found no route for {len(missing)} of {len(points) ** 2} location pairs, "
        f"for example from {examples}. Check that every location is on a road inside the "
        "region the OSRM server was prepared for."
    )


def _where(points: Sequence[tuple[float, float]], i: int) -> str:
    lat, lon = points[i]
    return f"location {i} (lat {lat:.6f}, lon {lon:.6f})"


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
