"""Tests of the OR-Tools adapter. Skipped unless the ``ortools`` extra is installed."""

from pathlib import Path

import pytest

pytest.importorskip("ortools")

from hypothesis import HealthCheck, given, settings

from dispatchlab.bench.generator import CityConfig, generate_city
from dispatchlab.bench.lilim import load_instance
from dispatchlab.feasibility import check_solution
from dispatchlab.instance import Instance
from dispatchlab.solvers import OrTools, get_solver
from tests.helpers import driver, line_instance, order
from tests.strategies import random_instances

LILIM = Path(__file__).parent / "data" / "lilim"


def test_solves_a_li_lim_instance() -> None:
    inst = Instance.build(load_instance(LILIM / "lc101.txt").problem)
    solver = OrTools(time_limit=2)
    report = check_solution(inst, solver.solve(inst))
    assert report.is_feasible
    assert report.cost.unassigned == 0
    assert solver.last_info is not None
    assert solver.last_info.status.startswith("ROUTING_")
    assert solver.last_info.dropped_orders == 0  # no breaks: the models agree


def test_impossible_order_stays_unassigned() -> None:
    inst = line_instance([order("ok", 0.1, 0.2), order("heavy", 0.1, 0.2, load={"weight_kg": 500})])
    solution = OrTools(time_limit=0.5).solve(inst)
    assert solution.unassigned == ("heavy",)
    assert check_solution(inst, solution).is_feasible


def test_vehicles_first_uses_one_vehicle_where_two_are_shorter() -> None:
    # Two drivers at opposite ends: two routes are shorter, but one driver can do both.
    inst = line_instance(
        [order("left", 0.1, 0.2), order("right", 0.9, 0.8)],
        [driver("a", depot=0.0), driver("b", depot=1.0)],
    )
    flat = check_solution(inst, OrTools(time_limit=0.5).solve(inst)).cost
    lex = check_solution(inst, OrTools(hierarchical=True, time_limit=0.5).solve(inst)).cost
    assert (flat.vehicles_used, lex.vehicles_used) == (2, 1)


@settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(instance=random_instances(max_orders=6, max_drivers=3, pinned=True))
def test_solutions_always_pass_the_checker(instance: Instance) -> None:
    solver = OrTools(time_limit=0.1)
    solution = solver.solve(instance)
    report = check_solution(instance, solution)
    assert report.is_feasible, [v.message for v in report.violations]
    every = {o.id for o in instance.problem.orders}
    assert solution.assigned_order_ids() | set(solution.unassigned) == every
    assert solver.last_info is not None
    assert solver.last_info.reinserted_orders <= solver.last_info.dropped_orders


def test_registry() -> None:
    assert get_solver("ortools").name == "ortools"
    assert get_solver("ortools-vehicles").name == "ortools-vehicles"


@settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(instance=random_instances(max_orders=6, max_drivers=3, pinned=True, policies=["flexible"]))
def test_flexible_breaks_accept_every_ortools_route(instance: Instance) -> None:
    """OR-Tools places breaks anywhere on a leg too, so nothing is dropped (#16)."""
    solver = OrTools(time_limit=0.1)
    solver.solve(instance)
    assert solver.last_info is not None
    assert solver.last_info.dropped_orders == 0


def test_no_order_is_dropped_on_a_city_day() -> None:
    problem = generate_city(CityConfig(n_orders=30, n_drivers=5), seed=1)
    inst = Instance.build(problem.model_copy(update={"break_policy": "flexible"}))
    solver = OrTools(time_limit=2)
    assert check_solution(inst, solver.solve(inst)).is_feasible
    assert solver.last_info is not None
    assert solver.last_info.dropped_orders == 0
