"""Road geometry for maps from an OSRM server's route service.

Only the drawn lines come from OSRM; distances and times in the report still come from
the instance's travel matrix. A road-network matrix provider is tracked in issue #9.
"""

import json
import logging
import urllib.request
from collections.abc import Sequence
from urllib.parse import urlsplit

from dispatchlab.viz.maps import LatLon

log = logging.getLogger(__name__)


class OsrmGeometry:
    """Follows the roads between consecutive points, one request per route.

    When OSRM cannot answer (unreachable, no route, too many points), the route is
    drawn with straight lines and counted in :attr:`failures`.
    """

    def __init__(self, url: str, *, profile: str = "driving", timeout: float = 10.0) -> None:
        if urlsplit(url).scheme not in ("http", "https"):
            raise ValueError(f"OSRM URL must start with http:// or https://, got {url!r}")
        self.url = url.rstrip("/")
        self.profile = profile
        self.timeout = timeout
        self.failures = 0

    def path(self, points: Sequence[LatLon]) -> list[LatLon]:
        if len(points) < 2:
            return list(points)
        coords = ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in points)
        url = (
            f"{self.url}/route/v1/{self.profile}/{coords}"
            "?overview=full&geometries=geojson&steps=false"
        )
        try:
            with urllib.request.urlopen(url, timeout=self.timeout) as response:
                data = json.load(response)
            if data.get("code") != "Ok":
                raise ValueError(data.get("message") or data.get("code"))
            line = data["routes"][0]["geometry"]["coordinates"]
            return [(float(lat), float(lon)) for lon, lat in line]
        except (OSError, ValueError, LookupError, TypeError) as exc:
            self.failures += 1
            log.warning("OSRM route failed, drawing straight lines: %s", exc)
            return list(points)
