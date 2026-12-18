"""On-disk caching for matrix providers whose results are slow or costly to compute."""

import hashlib
import os
import tempfile
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from dispatchlab.matrix.base import MatrixProvider, TravelMatrix
from dispatchlab.models import AnyLocation


@dataclass(frozen=True)
class CachedProvider:
    """Wraps another provider and stores its matrices as ``.npz`` files.

    The cache key combines the inner provider's :meth:`cache_key` with the exact
    coordinates in order, so any change to either produces a new entry. Unreadable cache
    files are ignored and rebuilt.
    """

    inner: MatrixProvider
    cache_dir: Path

    def cache_key(self) -> str:
        return self.inner.cache_key()

    def path_for(self, locations: Sequence[AnyLocation]) -> Path:
        digest = hashlib.sha256(self.inner.cache_key().encode())
        coords = np.array([loc.coords() for loc in locations], dtype=np.float64)
        digest.update(coords.tobytes())
        return self.cache_dir / f"{digest.hexdigest()}.npz"

    def build(self, locations: Sequence[AnyLocation]) -> TravelMatrix:
        path = self.path_for(locations)
        cached = _load(path, len(locations))
        if cached is not None:
            return cached
        matrix = self.inner.build(locations)
        _store(path, matrix)
        return matrix


def _load(path: Path, size: int) -> TravelMatrix | None:
    try:
        with np.load(path) as data:
            matrix = TravelMatrix(distance=data["distance"], duration=data["duration"])
    except (OSError, KeyError, ValueError, zipfile.BadZipFile):
        return None
    return matrix if matrix.size == size else None


def _store(path: Path, matrix: TravelMatrix) -> None:
    """Write atomically so a crash or a concurrent run never leaves a half-written file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as fh:
            np.savez(fh, distance=matrix.distance, duration=matrix.duration)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
