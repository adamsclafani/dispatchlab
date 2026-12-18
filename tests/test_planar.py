import math
from typing import Any

import numpy as np
import pytest
from pydantic import ValidationError

from dispatchlab.feasibility import check_solution
from dispatchlab.instance import Instance
from dispatchlab.matrix import EuclideanProvider, HaversineProvider
from dispatchlab.models import Location, Order, PlanarLocation, Problem
from dispatchlab.solvers import GreedyInsertion


def planar_problem(**driver_overrides: Any) -> dict[str, Any]:
    return {
        "orders": [
            {
                "id": "o1",
                "pickup": {"x": 3, "y": 4},
                "delivery": {"x": 6, "y": 8},
                "pickup_window": {"start": 0, "end": 100},
                "delivery_window": {"start": 0, "end": 100},
            }
        ],
        "vehicles": [{"id": "v1", "capacity": {"weight_kg": 10}}],
        "drivers": [
            {
                "id": "d1",
                "vehicle_id": "v1",
                "start_location": {"x": 0, "y": 0},
                "shift": {"start": 0, "end": 100},
                **driver_overrides,
            }
        ],
    }


def test_json_picks_the_location_kind() -> None:
    order = Order.model_validate(
        {
            "id": "o1",
            "pickup": {"x": 1, "y": 2},
            "delivery": {"lat": 1, "lon": 2},
            "pickup_window": {"start": 0, "end": 1},
            "delivery_window": {"start": 0, "end": 1},
        }
    )
    assert order.pickup == PlanarLocation(x=1, y=2)
    assert order.delivery == Location(lat=1, lon=2)


def test_planar_coordinates_are_unbounded() -> None:
    assert PlanarLocation(x=1000, y=-500).coords() == (1000, -500)


def test_problem_rejects_mixed_location_kinds() -> None:
    raw = planar_problem(start_location={"lat": 52.0, "lon": 4.0})
    with pytest.raises(ValidationError, match="mixes lat/lon and x/y"):
        Problem.model_validate(raw)


def test_is_planar(tiny_problem: Problem) -> None:
    assert Problem.model_validate(planar_problem()).is_planar
    assert not tiny_problem.is_planar


def test_euclidean_provider() -> None:
    points = [PlanarLocation(x=0, y=0), PlanarLocation(x=3, y=4)]
    matrix = EuclideanProvider(speed=2).build(points)
    np.testing.assert_allclose(matrix.distance, [[0, 5], [5, 0]])
    np.testing.assert_allclose(matrix.duration, [[0, 2.5], [2.5, 0]])


def test_euclidean_provider_handles_no_locations() -> None:
    assert EuclideanProvider().build([]).size == 0


def test_providers_reject_the_wrong_location_kind() -> None:
    with pytest.raises(ValueError, match="need x/y locations"):
        EuclideanProvider().build([Location(lat=0, lon=0)])
    with pytest.raises(ValueError, match="need lat/lon locations"):
        HaversineProvider().build([PlanarLocation(x=0, y=0)])


def test_planar_problem_end_to_end() -> None:
    instance = Instance.build(Problem.model_validate(planar_problem()))
    sol = GreedyInsertion().solve(instance)
    report = check_solution(instance, sol)
    assert report.is_feasible
    # 0,0 -> 3,4 -> 6,8 -> 0,0 is 5 + 5 + 10.
    assert report.cost.distance == pytest.approx(20)
    assert report.cost.duration == pytest.approx(20)
    assert math.isclose(report.schedules["d1"].visits[1].arrival, 10)
