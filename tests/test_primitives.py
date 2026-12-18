import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from dispatchlab.models import Load, Location, TimeWindow

amounts = st.floats(min_value=0, max_value=1e6, allow_nan=False, allow_infinity=False)
loads = st.builds(Load, weight_kg=amounts, volume_m3=amounts)


class TestLocation:
    def test_accepts_valid_coordinates(self) -> None:
        loc = Location(lat=52.37, lon=4.89)
        assert (loc.lat, loc.lon) == (52.37, 4.89)

    @pytest.mark.parametrize(("lat", "lon"), [(90.1, 0), (-90.1, 0), (0, 180.1), (0, -180.1)])
    def test_rejects_out_of_range(self, lat: float, lon: float) -> None:
        with pytest.raises(ValidationError):
            Location(lat=lat, lon=lon)

    def test_rejects_nan(self) -> None:
        with pytest.raises(ValidationError):
            Location(lat=float("nan"), lon=0)

    def test_is_immutable(self) -> None:
        loc = Location(lat=1, lon=2)
        with pytest.raises(ValidationError):
            loc.lat = 3  # type: ignore[misc]


class TestTimeWindow:
    def test_rejects_end_before_start(self) -> None:
        with pytest.raises(ValidationError, match="before it starts"):
            TimeWindow(start=10, end=5)

    def test_rejects_negative_times(self) -> None:
        with pytest.raises(ValidationError):
            TimeWindow(start=-1, end=5)

    def test_zero_width_window_is_allowed(self) -> None:
        assert TimeWindow(start=7, end=7).width == 0

    def test_contains_is_closed_on_both_ends(self) -> None:
        tw = TimeWindow(start=10, end=20)
        assert tw.contains(10)
        assert tw.contains(20)
        assert not tw.contains(9.9)
        assert not tw.contains(20.1)

    @given(a=st.integers(0, 10_000), b=st.integers(0, 10_000))
    def test_window_contains_its_own_bounds(self, a: int, b: int) -> None:
        tw = TimeWindow(start=min(a, b), end=max(a, b))
        assert tw.contains(tw.start)
        assert tw.contains(tw.end)
        assert tw.contains_window(tw)


class TestLoad:
    def test_defaults_to_zero(self) -> None:
        assert Load() == Load(weight_kg=0, volume_m3=0)

    def test_rejects_negative(self) -> None:
        with pytest.raises(ValidationError):
            Load(weight_kg=-1)

    def test_fits_within_checks_both_dimensions(self) -> None:
        cap = Load(weight_kg=10, volume_m3=1)
        assert Load(weight_kg=10, volume_m3=1).fits_within(cap)
        assert not Load(weight_kg=10.5, volume_m3=0.1).fits_within(cap)
        assert not Load(weight_kg=1, volume_m3=1.5).fits_within(cap)

    @given(a=loads, b=loads)
    def test_addition_is_commutative(self, a: Load, b: Load) -> None:
        assert a + b == b + a

    @given(a=loads, b=loads)
    def test_a_part_fits_within_the_sum(self, a: Load, b: Load) -> None:
        assert a.fits_within(a + b)
