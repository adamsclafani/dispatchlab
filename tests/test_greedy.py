from itertools import pairwise

import pytest
from hypothesis import HealthCheck, given, settings

from dispatchlab.feasibility import IncrementalEvaluator, check_solution
from dispatchlab.instance import Instance
from dispatchlab.models import Problem
from dispatchlab.solvers import ALNS, Given, GreedyInsertion, get_solver, insert_orders
from dispatchlab.solvers.greedy import insertion_candidates
from tests.helpers import driver, line_instance, order
from tests.strategies import random_instances


def test_insertion_candidates_enumerates_all_positions() -> None:
    dist = [[float(abs(a - b)) for b in range(6)] for a in range(6)]
    cands = insertion_candidates(dist, [0, 2, 3, 1], pickup=4, delivery=5)
    # A route of 2 stops has 3 slots, so 3 + 2 + 1 = 6 (i, j) pairs with i <= j.
    assert sorted((i, j) for _, i, j in cands) == [
        (0, 0), (0, 1), (0, 2), (1, 1), (1, 2), (2, 2)
    ]  # fmt: skip
    # Delta matches a direct recomputation for every candidate.
    route = [2, 3]

    def length(path: list[int]) -> float:
        return sum(dist[a][b] for a, b in pairwise(path))

    base = length([0, *route, 1])
    for delta, i, j in cands:
        new = [0, *route[:i], 4, *route[i:j], 5, *route[j:], 1]
        assert delta == pytest.approx(length(new) - base)


def test_solves_tiny_problem(tiny_problem: Problem) -> None:
    instance = Instance.build(tiny_problem)
    sol = GreedyInsertion().solve(instance)
    report = check_solution(instance, sol)
    assert report.is_feasible, [v.message for v in report.violations]
    assert sol.unassigned == ()


def test_impossible_order_is_unassigned() -> None:
    inst = line_instance([order("ok", 0.1, 0.2), order("heavy", 0.1, 0.2, load={"weight_kg": 500})])
    sol = GreedyInsertion().solve(inst)
    assert sol.unassigned == ("heavy",)
    assert check_solution(inst, sol).is_feasible


def test_prefers_the_nearby_driver() -> None:
    inst = line_instance(
        [order("o1", 1.0, 1.1)],
        [driver("far", depot=0.0), driver("near", depot=1.0)],
    )
    (route,) = GreedyInsertion().solve(inst).routes
    assert route.driver_id == "near"


def test_chains_orders_on_one_route_when_cheaper() -> None:
    # Opening the second driver's route would add 800 m; extending the first adds 400 m.
    inst = line_instance(
        [order("o1", 0.1, 0.2), order("o2", 0.3, 0.4)], [driver("d1"), driver("d2")]
    )
    sol = GreedyInsertion().solve(inst)
    (route,) = sol.routes
    assert route.order_ids() == {"o1", "o2"}
    assert check_solution(inst, sol).cost.distance == pytest.approx(800)


def test_is_deterministic(tiny_problem: Problem) -> None:
    instance = Instance.build(tiny_problem)
    assert GreedyInsertion().solve(instance, seed=1) == GreedyInsertion().solve(instance, seed=2)


def test_registry() -> None:
    assert isinstance(get_solver("greedy"), GreedyInsertion)
    with pytest.raises(ValueError, match="unknown solver 'nope'"):
        get_solver("nope")


@settings(max_examples=150, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(random_instances(pinned=True))
def test_greedy_solutions_always_pass_the_checker(instance: Instance) -> None:
    sol = GreedyInsertion().solve(instance)
    report = check_solution(instance, sol)
    assert report.is_feasible, [v.message for v in report.violations]
    every_order = {o.id for o in instance.problem.orders}
    assert sol.assigned_order_ids() | set(sol.unassigned) == every_order
    assert not sol.assigned_order_ids() & set(sol.unassigned)


def test_insert_orders_keeps_existing_stops_in_order() -> None:
    inst = line_instance(
        [order("o1", 0.1, 0.5), order("o2", 0.2, 0.3), order("o3", 0.9, 0.1, pw=(0, 10))]
    )
    idx = inst.nodes
    ev = IncrementalEvaluator(inst)
    p1, d1 = idx.pickup(0), idx.delivery(0)
    states = [ev.route(0, [p1, d1])]
    assert insert_orders(states, [2, 1]) == [2]  # o3 cannot be reached by t = 10
    route = states[0].route
    assert route.index(p1) < route.index(d1)
    assert set(route) == {p1, d1, idx.pickup(1), idx.delivery(1)}
    assert insert_orders([], [0]) == [0]


def test_given_returns_its_solution_and_warm_starts_alns() -> None:
    inst = line_instance([order("o1", 0.1, 0.2), order("o2", 0.3, 0.4)])
    plan = GreedyInsertion().solve(inst)
    assert Given(plan).solve(inst) is plan
    alns = ALNS(construction=Given(plan), max_iterations=10)
    assert check_solution(inst, alns.solve(inst)).is_feasible
    assert alns.last_stats is not None
    assert alns.last_stats.initial is not None
    assert alns.last_stats.initial.unassigned == 0
