from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from dispatchlab.matrix import CachedProvider, HaversineProvider, TravelMatrix
from dispatchlab.models import AnyLocation, Location

POINTS = [Location(lat=52.37, lon=4.89), Location(lat=52.36, lon=4.88)]


@dataclass
class CountingProvider:
    inner: HaversineProvider = field(default_factory=HaversineProvider)
    calls: int = 0

    def build(self, locations: Sequence[AnyLocation]) -> TravelMatrix:
        self.calls += 1
        return self.inner.build(locations)

    def cache_key(self) -> str:
        return self.inner.cache_key()


def test_second_build_hits_the_cache(tmp_path: Path) -> None:
    counting = CountingProvider()
    cached = CachedProvider(counting, tmp_path)
    first = cached.build(POINTS)
    second = cached.build(POINTS)
    assert counting.calls == 1
    np.testing.assert_array_equal(first.distance, second.distance)
    np.testing.assert_array_equal(first.duration, second.duration)


def test_different_coordinates_or_settings_miss(tmp_path: Path) -> None:
    counting = CountingProvider()
    cached = CachedProvider(counting, tmp_path)
    cached.build(POINTS)
    cached.build(list(reversed(POINTS)))
    assert counting.calls == 2

    other = CachedProvider(HaversineProvider(speed_kmh=40), tmp_path)
    assert other.path_for(POINTS) != cached.path_for(POINTS)


def test_corrupt_cache_file_is_rebuilt(tmp_path: Path) -> None:
    counting = CountingProvider()
    cached = CachedProvider(counting, tmp_path)
    cached.path_for(POINTS).write_bytes(b"not an npz file")
    matrix = cached.build(POINTS)
    assert counting.calls == 1
    assert matrix.size == 2
    # And the rebuilt entry is now valid.
    cached.build(POINTS)
    assert counting.calls == 1


def test_creates_missing_cache_directory(tmp_path: Path) -> None:
    cached = CachedProvider(HaversineProvider(), tmp_path / "nested" / "dir")
    cached.build(POINTS)
    assert list((tmp_path / "nested" / "dir").glob("*.npz"))
    assert not list((tmp_path / "nested" / "dir").glob("*.tmp"))
