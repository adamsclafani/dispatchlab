"""Straight-line (great-circle) travel estimates, the baseline when no road data exists."""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from dispatchlab.matrix.base import FloatMatrix, TravelMatrix
from dispatchlab.models import AnyLocation, Location

EARTH_RADIUS_M = 6_371_008.8
"""Mean earth radius (IUGG), in meters."""


def haversine_distances(locations: Sequence[Location]) -> FloatMatrix:
    """Pairwise great-circle distances in meters, computed in one vectorized pass."""
    if not locations:
        return np.zeros((0, 0))
    lat = np.radians([loc.lat for loc in locations])
    lon = np.radians([loc.lon for loc in locations])
    dlat = lat[:, None] - lat[None, :]
    dlon = lon[:, None] - lon[None, :]
    a = np.sin(dlat / 2) ** 2 + np.cos(lat)[:, None] * np.cos(lat)[None, :] * np.sin(dlon / 2) ** 2
    # Clip guards against rounding pushing antipodal points just above 1.
    distances: FloatMatrix = 2 * EARTH_RADIUS_M * np.arcsin(np.sqrt(np.clip(a, 0.0, 1.0)))
    return distances


@dataclass(frozen=True)
class HaversineProvider:
    """Great-circle distance scaled by a detour factor, at a constant average speed.

    The detour factor approximates how much longer road paths are than straight lines;
    1.3 is a common urban rule of thumb.
    """

    speed_kmh: float = 25.0
    detour_factor: float = 1.3

    def __post_init__(self) -> None:
        if not self.speed_kmh > 0:
            raise ValueError("speed_kmh must be positive")
        if not self.detour_factor >= 1:
            raise ValueError("detour_factor must be at least 1")

    def build(self, locations: Sequence[AnyLocation]) -> TravelMatrix:
        distance = haversine_distances(_geographic(locations)) * self.detour_factor
        duration = distance / (self.speed_kmh / 3.6)
        return TravelMatrix(distance=distance, duration=duration)

    def cache_key(self) -> str:
        return f"haversine/v1/speed={self.speed_kmh!r}/detour={self.detour_factor!r}"


def _geographic(locations: Sequence[AnyLocation]) -> list[Location]:
    out = [loc for loc in locations if isinstance(loc, Location)]
    if len(out) != len(locations):
        raise ValueError("haversine distances need lat/lon locations; use EuclideanProvider")
    return out
