"""Distance and travel-time matrices: haversine baseline, OSRM road network, caching,
and a provider protocol."""

from dispatchlab.matrix.base import MatrixProvider, TravelMatrix
from dispatchlab.matrix.cache import CachedProvider
from dispatchlab.matrix.euclidean import EuclideanProvider
from dispatchlab.matrix.haversine import EARTH_RADIUS_M, HaversineProvider, haversine_distances
from dispatchlab.matrix.osrm import OsrmError, OsrmProvider
from dispatchlab.matrix.subset import SubsetProvider

__all__ = [
    "EARTH_RADIUS_M",
    "CachedProvider",
    "EuclideanProvider",
    "HaversineProvider",
    "MatrixProvider",
    "OsrmError",
    "OsrmProvider",
    "SubsetProvider",
    "TravelMatrix",
    "haversine_distances",
]
