"""A provider that reads travel costs from an existing matrix instead of computing them."""

import hashlib
from collections.abc import Sequence

import numpy as np

from dispatchlab.matrix.base import TravelMatrix
from dispatchlab.models import AnyLocation


class SubsetProvider:
    """Builds matrices from the rows and columns of a matrix that is already known.

    Every location passed to :meth:`build` must be one of ``locations``. The simulator uses
    this for its residual problems, whose locations all come from the original problem:
    re-planning then sees exactly the same numbers and never calls a slow provider, such
    as a road-network service, again.
    """

    def __init__(self, locations: Sequence[AnyLocation], matrix: TravelMatrix) -> None:
        if len(locations) != matrix.size:
            raise ValueError(f"{len(locations)} locations for a matrix of size {matrix.size}")
        self._node: dict[AnyLocation, int] = {}
        for k, loc in enumerate(locations):
            self._node.setdefault(loc, k)
        self.matrix = matrix

    def build(self, locations: Sequence[AnyLocation]) -> TravelMatrix:
        try:
            rows = np.array([self._node[loc] for loc in locations], dtype=np.intp)
        except KeyError as exc:
            raise ValueError(f"location {exc.args[0]} is not in the original matrix") from None
        cells = np.ix_(rows, rows)
        return TravelMatrix(
            distance=self.matrix.distance[cells], duration=self.matrix.duration[cells]
        )

    def cache_key(self) -> str:
        digest = hashlib.sha256(self.matrix.distance.tobytes())
        digest.update(self.matrix.duration.tobytes())
        return f"subset-{digest.hexdigest()[:16]}"
