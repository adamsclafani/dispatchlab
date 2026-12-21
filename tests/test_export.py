import pytest

from dispatchlab.feasibility import ViolationKind, check_solution
from dispatchlab.feasibility.export import ReportSummary, summarize
from dispatchlab.models import Solution, StopKind
from tests.helpers import driver, line_instance, order


def _solution(stops: list[tuple[str, str]], driver_id: str = "d1") -> Solution:
    return Solution.model_validate(
        {
            "routes": [
                {"driver_id": driver_id, "stops": [{"order_id": o, "kind": k} for o, k in stops]}
            ]
        }
    )


def test_feasible_route_is_summarized_stop_by_stop() -> None:
    instance = line_instance(
        [order("o1", 0.1, 0.3, pw=(200, 900), load={"weight_kg": 10, "volume_m3": 1})],
        [driver("d1", breaks=[(0, 100, 600)])],
    )
    sol = _solution([("o1", "pickup"), ("o1", "delivery")])
    summary = summarize(instance, check_solution(instance, sol))

    assert summary.feasible
    assert summary.violations == ()
    assert summary.cost.vehicles_used == 1
    assert summary.cost.distance == pytest.approx(600)
    (schedule,) = summary.schedules
    assert schedule.driver_id == "d1"
    pickup, delivery = schedule.visits
    assert (pickup.order_id, pickup.kind) == ("o1", StopKind.PICKUP)
    assert delivery.kind is StopKind.DELIVERY
    # The 600 s break must start by 100 s, so it is taken on the way to the first stop
    # and the driver arrives at 700, after the window opened at 200.
    assert schedule.breaks[0].after_stop == 0
    assert pickup.arrival == pytest.approx(700)
    assert (pickup.window.start, pickup.window.end) == (200, 900)
    assert pickup.weight_kg == 10
    assert delivery.weight_kg == 0
    assert schedule.end_arrival == pytest.approx(700 + 200 + 300)


def test_violations_keep_their_details() -> None:
    instance = line_instance([order("o1", 0.1, 0.2, dw=(0, 50))], [driver("d1")])
    sol = _solution([("o1", "pickup"), ("o1", "delivery")])
    summary = summarize(instance, check_solution(instance, sol))

    assert not summary.feasible
    (v,) = summary.violations
    assert v.kind is ViolationKind.TIME_WINDOW
    assert (v.driver_id, v.order_id, v.stop_index) == ("d1", "o1", 1)
    assert v.amount == pytest.approx(150)


def test_summary_round_trips_through_json() -> None:
    instance = line_instance([order("o1", 0.1, 0.2)], [driver("d1")])
    sol = _solution([("o1", "pickup"), ("o1", "delivery")])
    summary = summarize(instance, check_solution(instance, sol))
    assert ReportSummary.model_validate_json(summary.model_dump_json()) == summary
