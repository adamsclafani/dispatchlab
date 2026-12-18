import math

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from dispatchlab.matrix import EARTH_RADIUS_M, HaversineProvider, TravelMatrix, haversine_distances
from dispatchlab.models import Location

locations = st.builds(
    Location,
    lat=st.floats(-89.9, 89.9),
    lon=st.floats(-179.9, 179.9),
)

ONE_DEGREE_M = math.pi * EARTH_RADIUS_M / 180


@pytest.mark.parametrize(
    ("a", "b", "expected_m"),
    [
        # One degree along a meridian and along the equator are both pi * R / 180.
        (Location(lat=0, lon=0), Location(lat=1, lon=0), ONE_DEGREE_M),
        (Location(lat=0, lon=0), Location(lat=0, lon=1), ONE_DEGREE_M),
        # Antipodal points are half the circumference apart.
        (Location(lat=0, lon=0), Location(lat=0, lon=180), math.pi * EARTH_RADIUS_M),
        # At 60 degrees latitude a degree of longitude is roughly half as long.
        (Location(lat=60, lon=0), Location(lat=60, lon=1), 55_597.0),
    ],
)
def test_reference_distances(a: Location, b: Location, expected_m: float) -> None:
    got = haversine_distances([a, b])[0, 1]
    assert got == pytest.approx(expected_m, rel=1e-3)


@given(st.lists(locations, min_size=1, max_size=8))
def test_distance_matrix_is_a_metric(points: list[Location]) -> None:
    d = haversine_distances(points)
    assert np.allclose(np.diag(d), 0)
    assert np.allclose(d, d.T)
    # Triangle inequality, with slack for floating point.
    assert np.all(d[:, None, :] <= d[:, :, None] + d[None, :, :] + 1e-6)


def test_empty_input() -> None:
    assert haversine_distances([]).shape == (0, 0)


def test_provider_applies_detour_and_speed() -> None:
    provider = HaversineProvider(speed_kmh=36, detour_factor=1.5)
    matrix = provider.build([Location(lat=0, lon=0), Location(lat=1, lon=0)])
    assert matrix.distance[0, 1] == pytest.approx(ONE_DEGREE_M * 1.5)
    assert matrix.duration[0, 1] == pytest.approx(ONE_DEGREE_M * 1.5 / 10)  # 36 km/h = 10 m/s


@pytest.mark.parametrize(("speed", "detour"), [(0, 1.3), (-5, 1.3), (25, 0.9)])
def test_provider_rejects_bad_settings(speed: float, detour: float) -> None:
    with pytest.raises(ValueError):  # noqa: PT011
        HaversineProvider(speed_kmh=speed, detour_factor=detour)


def test_cache_key_reflects_settings() -> None:
    assert HaversineProvider().cache_key() != HaversineProvider(speed_kmh=30).cache_key()


class TestTravelMatrix:
    def test_rejects_non_square(self) -> None:
        with pytest.raises(ValueError, match="square"):
            TravelMatrix(distance=np.zeros((2, 3)), duration=np.zeros((2, 3)))

    def test_rejects_shape_mismatch(self) -> None:
        with pytest.raises(ValueError, match="differ in shape"):
            TravelMatrix(distance=np.zeros((2, 2)), duration=np.zeros((3, 3)))

    def test_rejects_negative(self) -> None:
        with pytest.raises(ValueError, match="non-negative"):
            TravelMatrix(distance=-np.ones((2, 2)), duration=np.zeros((2, 2)))

    def test_rejects_nan(self) -> None:
        with pytest.raises(ValueError, match="finite"):
            TravelMatrix(distance=np.full((1, 1), np.nan), duration=np.zeros((1, 1)))
