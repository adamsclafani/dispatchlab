"""The travel matrix type and the protocol every matrix provider implements."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

import numpy as np
from numpy.typing import NDArray

from dispatchlab.models import AnyLocation

FloatMatrix = NDArray[np.float64]


@dataclass(frozen=True, eq=False)
class TravelMatrix:
    """Dense, square matrices of travel distance (meters) and duration (seconds).

    Entry ``[i, j]`` is the cost of travelling from node ``i`` to node ``j``. The matrices
    need not be symmetric: road networks usually are not.
    """

    distance: FloatMatrix
    duration: FloatMatrix

    def __post_init__(self) -> None:
        for name, values in (("distance", self.distance), ("duration", self.duration)):
            if values.ndim != 2 or values.shape[0] != values.shape[1]:
                raise ValueError(f"{name} matrix must be square, got shape {values.shape}")
            if not np.all(np.isfinite(values)) or np.any(values < 0):
                raise ValueError(f"{name} matrix must be finite and non-negative")
        if self.distance.shape != self.duration.shape:
            raise ValueError(
                f"distance {self.distance.shape} and duration {self.duration.shape} "
                "matrices differ in shape"
            )

    @property
    def size(self) -> int:
        return int(self.distance.shape[0])


class MatrixProvider(Protocol):
    """Builds a :class:`TravelMatrix` for an ordered list of locations."""

    def build(self, locations: Sequence[AnyLocation]) -> TravelMatrix: ...

    def cache_key(self) -> str:
        """A string that changes whenever the provider would produce different numbers."""
        ...
