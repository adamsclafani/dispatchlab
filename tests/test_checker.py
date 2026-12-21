from collections.abc import Sequence
from typing import Any

import pytest

from dispatchlab.feasibility import ViolationKind, check_solution
from dispatchlab.instance import Instance
from dispatchlab.models import Problem, Solution
from tests.helpers import driver, line_instance, order, with_unchecked_breaks

K = ViolationKind


def pu(oid: str) -> dict[str, str]:
    return {"order_id": oid, "kind": "pickup"}


def dl(oid: str) -> dict[str, str]:
    return {"order_id": oid, "kind": "delivery"}


def solution(routes: dict[str, list[dict[str, str]]], unassigned: Sequence[str] = ()) -> Solution:
    return Solution.model_validate(
        {
            "routes": [{"driver_id": d, "stops": s} for d, s in routes.items()],
            "unassigned": list(unassigned),
        }
    )


def base() -> Instance:
    """Two drivers, two light orders, generous windows: easy to make feasible."""
    return line_instance(
        [
            order("o1", 0.1, 0.2, load={"weight_kg": 10, "volume_m3": 1}),
            order("o2", 0.3, 0.4, load={"weight_kg": 10, "volume_m3": 1}),
        ],
        [driver("d1"), driver("d2")],
    )


def test_feasible_solution() -> None:
    sol = solution({"d1": [pu("o1"), dl("o1")], "d2": [pu("o2"), dl("o2")]})
    report = check_solution(base(), sol)
    assert report.is_feasible, report.violations
    assert report.cost.vehicles_used == 2
    assert report.cost.unassigned == 0
    assert report.cost.distance == pytest.approx(400 + 800)
    assert set(report.schedules) == {"d1", "d2"}


def test_unassigned_orders_are_allowed() -> None:
    sol = solution({"d1": [pu("o1"), dl("o1")]}, unassigned=["o2"])
    report = check_solution(base(), sol)
    assert report.is_feasible
    assert report.cost.unassigned == 1
    assert report.cost.vehicles_used == 1


def test_empty_routes_cost_nothing() -> None:
    sol = solution({"d1": [], "d2": []}, unassigned=["o1", "o2"])
    report = check_solution(base(), sol)
    assert report.is_feasible
    assert report.cost.distance == 0
    assert report.cost.vehicles_used == 0


CASES: list[tuple[str, Instance, Solution, ViolationKind]] = [
    (
        "unknown driver",
        base(),
        solution({"d9": [pu("o1"), dl("o1")]}, unassigned=["o2"]),
        K.UNKNOWN_DRIVER,
    ),
    (
        "unknown order on a route",
        base(),
        solution({"d1": [pu("o1"), dl("o1"), pu("x")]}, unassigned=["o2"]),
        K.UNKNOWN_ORDER,
    ),
    (
        "unknown order in unassigned",
        base(),
        solution({}, unassigned=["o1", "o2", "x"]),
        K.UNKNOWN_ORDER,
    ),
    (
        "duplicate stop",
        base(),
        solution({"d1": [pu("o1"), dl("o1"), dl("o1")]}, unassigned=["o2"]),
        K.DUPLICATE,
    ),
    (
        "duplicate unassigned",
        base(),
        solution({}, unassigned=["o1", "o2", "o2"]),
        K.DUPLICATE,
    ),
    (
        "pickup without delivery",
        base(),
        solution({"d1": [pu("o1")]}, unassigned=["o2"]),
        K.INCOMPLETE_ORDER,
    ),
    (
        "delivery without pickup",
        base(),
        solution({"d1": [dl("o1")]}, unassigned=["o2"]),
        K.INCOMPLETE_ORDER,
    ),
    (
        "split across drivers",
        base(),
        solution({"d1": [pu("o1")], "d2": [dl("o1")]}, unassigned=["o2"]),
        K.SPLIT_ORDER,
    ),
    (
        "order missing",
        base(),
        solution({"d1": [pu("o1"), dl("o1")]}),
        K.UNACCOUNTED_ORDER,
    ),
    (
        "assigned and unassigned",
        base(),
        solution({"d1": [pu("o1"), dl("o1")]}, unassigned=["o1", "o2"]),
        K.ASSIGNED_AND_UNASSIGNED,
    ),
    (
        "delivery before pickup",
        base(),
        solution({"d1": [dl("o1"), pu("o1")]}, unassigned=["o2"]),
        K.PRECEDENCE,
    ),
    (
        "late delivery",
        line_instance([order("o1", 0.1, 0.9, dw=(0, 300))]),
        solution({"d1": [pu("o1"), dl("o1")]}),
        K.TIME_WINDOW,
    ),
    (
        "too heavy",
        line_instance([order("o1", 0.1, 0.2, load={"weight_kg": 150})]),
        solution({"d1": [pu("o1"), dl("o1")]}),
        K.CAPACITY_WEIGHT,
    ),
    (
        "too bulky",
        line_instance([order("o1", 0.1, 0.2, load={"volume_m3": 12})]),
        solution({"d1": [pu("o1"), dl("o1")]}),
        K.CAPACITY_VOLUME,
    ),
    (
        "shift overrun",
        line_instance([order("o1", 0.5, 0.6)], [driver("d1", shift=(0, 1000))]),
        solution({"d1": [pu("o1"), dl("o1")]}),
        K.SHIFT_END,
    ),
    (
        "break missed",
        # The model rejects these breaks, since the second cannot follow the first.
        with_unchecked_breaks(line_instance([order("o1", 0.1, 0.2)]), [(0, 10, 100), (20, 30, 10)]),
        solution({"d1": [pu("o1"), dl("o1")]}),
        K.BREAK_MISSED,
    ),
    (
        "pinned to another driver",
        line_instance([order("o1", 0.1, 0.2, driver_id="d2")], [driver("d1"), driver("d2")]),
        solution({"d1": [pu("o1"), dl("o1")]}),
        K.WRONG_DRIVER,
    ),
]


@pytest.mark.parametrize(
    ("instance", "sol", "kind"), [c[1:] for c in CASES], ids=[c[0] for c in CASES]
)
def test_violation_is_detected(instance: Instance, sol: Solution, kind: ViolationKind) -> None:
    report = check_solution(instance, sol)
    assert not report.is_feasible
    assert report.counts() == {kind: 1}, [v.message for v in report.violations]


def test_every_violation_kind_has_a_case() -> None:
    assert {c[3] for c in CASES} == set(ViolationKind)


def test_routes_with_structural_errors_are_not_simulated() -> None:
    sol = solution({"d1": [pu("o1"), dl("o1"), pu("x")], "d2": [pu("o2"), dl("o2")]})
    report = check_solution(base(), sol)
    assert set(report.schedules) == {"d2"}


def test_pinned_order_on_its_own_driver_is_feasible() -> None:
    inst = line_instance([order("o1", 0.1, 0.2, driver_id="d2")], [driver("d1"), driver("d2")])
    report = check_solution(inst, solution({"d2": [pu("o1"), dl("o1")]}))
    assert report.is_feasible, report.violations


def test_split_order_message() -> None:
    sol = solution({"d1": [pu("o1")], "d2": [dl("o1")]}, unassigned=["o2"])
    (v,) = check_solution(base(), sol).violations
    assert v.message == "o1 is picked up by d1 but delivered by d2"
    assert v.order_id == "o1"


def test_tiny_problem_hand_solution(tiny_problem: Problem) -> None:
    raw: dict[str, Any] = {
        "routes": [
            {"driver_id": "d1", "stops": [pu("o1"), pu("o2"), dl("o1"), dl("o2")]},
            {"driver_id": "d2", "stops": [pu("o3"), dl("o3")]},
        ]
    }
    report = check_solution(Instance.build(tiny_problem), Solution.model_validate(raw))
    assert report.is_feasible, [v.message for v in report.violations]
    assert report.cost.vehicles_used == 2
