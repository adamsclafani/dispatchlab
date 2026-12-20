"""Road geometry for maps from an OSRM server's route service.

Only the drawn lines come from this module; for distances and times along the roads,
build the instance with :class:`dispatchlab.matrix.OsrmProvider`.
"""

import logging
from collections.abc import Sequence

from dispatchlab.matrix.osrm import base_url, check_profile, coordinates, get_json
from dispatchlab.viz.maps import LatLon

log = logging.getLogger(__name__)


class OsrmGeometry:
    """Follows the roads between consecutive points, one request per route.

    When OSRM cannot answer (unreachable, no route, too many points), the route is
    drawn with straight lines and counted in :attr:`failures`.
    """

    def __init__(self, url: str, *, profile: str = "driving", timeout: float = 10.0) -> None:
        self.url = base_url(url)
        self.profile = check_profile(profile)
        self.timeout = timeout
        self.failures = 0

    def path(self, points: Sequence[LatLon]) -> list[LatLon]:
        if len(points) < 2:
            return list(points)
        url = (
            f"{self.url}/route/v1/{self.profile}/{coordinates(points)}"
            "?overview=full&geometries=geojson&steps=false"
        )
        try:
            data = get_json(url, self.timeout)
            line = data["routes"][0]["geometry"]["coordinates"]
            return [(float(lat), float(lon)) for lon, lat in line]
        except (ValueError, LookupError, TypeError) as exc:
            self.failures += 1
            log.warning("OSRM route failed, drawing straight lines: %s", exc)
            return list(points)
