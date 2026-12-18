"""Straight-line distances on a plane, as used by the Li & Lim benchmark."""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from dispatchlab.matrix.base import TravelMatrix
from dispatchlab.models import AnyLocation, PlanarLocation


@dataclass(frozen=True)
class EuclideanProvider:
    """Euclidean distance between x/y locations, in double precision.

    ``speed`` is distance units per second. The default of 1 makes travel time equal to
    distance, which is the Li & Lim convention.
    """

    speed: float = 1.0

    def __post_init__(self) -> None:
        if not self.speed > 0:
            raise ValueError("speed must be positive")

    def build(self, locations: Sequence[AnyLocation]) -> TravelMatrix:
        points = [loc for loc in locations if isinstance(loc, PlanarLocation)]
        if len(points) != len(locations):
            raise ValueError("Euclidean distances need x/y locations; use HaversineProvider")
        xy = np.array([(p.x, p.y) for p in points], dtype=np.float64).reshape(-1, 2)
        distance = np.sqrt(((xy[:, None, :] - xy[None, :, :]) ** 2).sum(axis=-1))
        return TravelMatrix(distance=distance, duration=distance / self.speed)

    def cache_key(self) -> str:
        return f"euclidean/v1/speed={self.speed!r}"
