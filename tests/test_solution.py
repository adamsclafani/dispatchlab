import pytest
from pydantic import ValidationError

from dispatchlab.models import Route, Solution, Stop, StopKind


def route(driver_id: str, *order_ids: str) -> Route:
    stops = [Stop(order_id=o, kind=k) for o in order_ids for k in StopKind]
    return Route(driver_id=driver_id, stops=tuple(stops))


def test_assigned_and_unassigned() -> None:
    sol = Solution(routes=(route("d1", "o1", "o2"), route("d2")), unassigned=("o3",))
    assert sol.assigned_order_ids() == {"o1", "o2"}
    empty = sol.route_for("d2")
    assert empty is not None
    assert empty.is_empty
    assert sol.route_for("nobody") is None


def test_empty_solution() -> None:
    assert Solution().assigned_order_ids() == frozenset()


def test_rejects_two_routes_for_one_driver() -> None:
    with pytest.raises(ValidationError, match=r"more than one route: \['d1'\]"):
        Solution(routes=(route("d1", "o1"), route("d1", "o2")))


def test_stop_kind_serializes_as_string() -> None:
    assert Stop(order_id="o1", kind=StopKind.PICKUP).model_dump(mode="json") == {
        "order_id": "o1",
        "kind": "pickup",
    }
