"""Distance and travel-time matrices: haversine baseline, caching, and a provider protocol."""

from dispatchlab.matrix.base import MatrixProvider, TravelMatrix
from dispatchlab.matrix.cache import CachedProvider
from dispatchlab.matrix.euclidean import EuclideanProvider
from dispatchlab.matrix.haversine import EARTH_RADIUS_M, HaversineProvider, haversine_distances

__all__ = [
    "EARTH_RADIUS_M",
    "CachedProvider",
    "EuclideanProvider",
    "HaversineProvider",
    "MatrixProvider",
    "TravelMatrix",
    "haversine_distances",
]
