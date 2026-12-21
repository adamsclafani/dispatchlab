from typing import Any

import pytest
from pydantic import ValidationError

from dispatchlab.models import Driver, Location, Order

A = {"lat": 52.0, "lon": 4.0}
B = {"lat": 52.1, "lon": 4.1}


def make_order(**overrides: Any) -> Order:
    data: dict[str, Any] = {
        "id": "o1",
        "pickup": A,
        "delivery": B,
        "pickup_window": {"start": 0, "end": 100},
        "delivery_window": {"start": 50, "end": 200},
    }
    data.update(overrides)
    return Order.model_validate(data)


def make_driver(**overrides: Any) -> Driver:
    data: dict[str, Any] = {
        "id": "d1",
        "vehicle_id": "v1",
        "start_location": A,
        "shift": {"start": 0, "end": 1000},
    }
    data.update(overrides)
    return Driver.model_validate(data)


class TestOrder:
    def test_defaults(self) -> None:
        order = make_order()
        assert order.pickup_service_time == 0
        assert order.release_time == 0
        assert order.load.weight_kg == 0

    def test_rejects_delivery_window_closing_before_pickup_opens(self) -> None:
        with pytest.raises(ValidationError, match="delivery window closes"):
            make_order(
                pickup_window={"start": 500, "end": 600},
                delivery_window={"start": 0, "end": 400},
            )

    def test_rejects_release_after_pickup_window(self) -> None:
        with pytest.raises(ValidationError, match="released after"):
            make_order(release_time=101)

    def test_rejects_unknown_fields(self) -> None:
        with pytest.raises(ValidationError):
            make_order(priority=3)

    def test_rejects_empty_id(self) -> None:
        with pytest.raises(ValidationError):
            make_order(id="")


class TestDriver:
    def test_returns_to_start_by_default(self) -> None:
        driver = make_driver()
        assert driver.return_location == Location.model_validate(A)

    def test_explicit_end_location(self) -> None:
        driver = make_driver(end_location=B)
        assert driver.return_location == Location.model_validate(B)

    def test_break_inside_shift(self) -> None:
        driver = make_driver(breaks=[{"window": {"start": 400, "end": 600}, "duration": 30}])
        assert len(driver.breaks) == 1

    def test_rejects_break_outside_shift(self) -> None:
        with pytest.raises(ValidationError, match="outside the shift"):
            make_driver(breaks=[{"window": {"start": 900, "end": 1100}, "duration": 30}])

    def test_overlapping_breaks_that_fit_one_after_another(self) -> None:
        # Taken by window start: 801-803, then 803-854, inside 802-851 (#21).
        windows = [(802, 851, 51), (801, 960, 2)]
        driver = make_driver(
            breaks=[{"window": {"start": a, "end": b}, "duration": d} for a, b, d in windows]
        )
        assert len(driver.breaks) == 2

    @pytest.mark.parametrize(
        ("windows", "number"),
        [
            ([(0, 0, 1), (0, 0, 1)], 2),  # same instant: the second starts 1 s late
            ([(0, 0, 52), (51, 51, 100)], 2),  # the first ends after the second closes
            ([(100, 130, 10), (0, 200, 150)], 1),  # taken by window start, not as given
        ],
    )
    def test_rejects_breaks_that_cannot_follow_each_other(
        self, windows: list[tuple[float, float, float]], number: int
    ) -> None:
        with pytest.raises(ValidationError, match=f"break {number} cannot start inside"):
            make_driver(
                breaks=[{"window": {"start": a, "end": b}, "duration": d} for a, b, d in windows]
            )

    def test_rejects_zero_length_break(self) -> None:
        with pytest.raises(ValidationError):
            make_driver(breaks=[{"window": {"start": 400, "end": 600}, "duration": 0}])
