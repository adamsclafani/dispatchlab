import itertools
import math
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from dispatchlab.bench.lilim import load_instance
from dispatchlab.feasibility import check_solution
from dispatchlab.instance import Instance
from dispatchlab.solvers import (
    ALNS,
    Given,
    GreedyInsertion,
    LocalSearch,
    build_solution,
    get_solver,
)
from dispatchlab.solvers.alns import Objective
from dispatchlab.solvers.alns.destroy import RandomRemoval
from dispatchlab.solvers.alns.repair import RegretInsertion
from tests.helpers import driver, line_instance, order
from tests.strategies import random_instances

LILIM = Path(__file__).parent / "data" / "lilim"

PROPERTY = settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow])

instances = st.one_of(
    random_instances(max_orders=8, max_drivers=3),
    random_instances(max_orders=8, min_drivers=2, max_drivers=3, loose=True, pinned=True),
)


def tangled() -> Instance:
    """Greedy's insertion order costs 3000 m here; 2600 m is possible (see M3 tests)."""
    return line_instance(
        [
            order("o1", 0.0, 0.4, pw=(2000, 12_000)),
            order("o2", 0.6, 0.4, pw=(2000, 2500)),
            order("o3", 0.9, 0.3, pw=(1000, 11_000)),
        ]
    )


@pytest.mark.parametrize("hierarchical", [False, True])
@PROPERTY
@given(
    instance=instances,
    seed=st.integers(0, 1000),
    local_search=st.booleans(),
    reheat_after=st.sampled_from([None, 5]),
)
def test_solutions_pass_the_checker_and_never_lose_to_the_start(
    hierarchical: bool, instance: Instance, seed: int, local_search: bool, reheat_after: int | None
) -> None:
    alns = ALNS(
        hierarchical=hierarchical,
        max_iterations=40,
        local_search=local_search,
        reheat_on_vehicle=reheat_after is not None,
        reheat_after=reheat_after,
    )
    solution = alns.solve(instance, seed=seed)
    report = check_solution(instance, solution)
    assert report.is_feasible, [v.message for v in report.violations]
    every = {o.id for o in instance.problem.orders}
    assert solution.assigned_order_ids() | set(solution.unassigned) == every

    greedy = check_solution(instance, GreedyInsertion().solve(instance)).cost
    objective = Objective.for_instance(instance, hierarchical=hierarchical)
    cost = report.cost
    assert (
        objective(cost.distance, cost.vehicles_used, cost.unassigned)
        <= objective(greedy.distance, greedy.vehicles_used, greedy.unassigned) + 1e-6
    )
    assert cost.unassigned <= greedy.unassigned
    if hierarchical and cost.unassigned == greedy.unassigned:
        # Serving one more order may take a vehicle more; otherwise vehicles never grow.
        assert cost.vehicles_used <= greedy.vehicles_used

    stats = alns.last_stats
    assert stats is not None
    assert stats.iterations <= 40
    assert sum(op.uses for op in stats.destroy.values()) == stats.iterations
    assert sum(op.uses for op in stats.repair.values()) == stats.iterations
    costs = [s.cost for s in stats.best_history]
    assert costs == sorted(costs, reverse=True)
    assert stats.best is not None
    assert stats.best.distance == pytest.approx(cost.distance)
    if not hierarchical:
        assert stats.reheats == []
    reheats = [r.iteration for r in stats.reheats]
    assert reheats == sorted(reheats)
    assert all(0 <= i <= stats.iterations for i in reheats)
    assert all(r.temperature > 0 for r in stats.reheats)


@pytest.mark.parametrize("hierarchical", [False, True])
def test_same_seed_same_run(hierarchical: bool) -> None:
    inst = Instance.build(load_instance(LILIM / "lr101.txt").problem)
    runs = []
    for _ in range(2):
        alns = ALNS(
            hierarchical=hierarchical,
            max_iterations=40,
            segment=10,
            reheat_on_vehicle=True,
            reheat_after=10,
        )
        solution = alns.solve(inst, seed=7)
        stats = alns.last_stats
        assert stats is not None
        # Everything but wall-clock times.
        trace = [(t[0], t[2], t[3], t[4]) for t in stats.trace]
        fleet = None
        if stats.fleet is not None:
            f = stats.fleet
            fleet = (f.attempts, f.removed, f.iterations, f.stopped_by)
        runs.append((solution, trace, fleet, stats.reheats))
    assert runs[0] == runs[1]
    assert (runs[0][2] is not None) == hierarchical
    assert bool(runs[0][3]) == hierarchical


def test_beats_local_search_on_a_li_lim_instance() -> None:
    inst = Instance.build(load_instance(LILIM / "lr101.txt").problem)
    ls = check_solution(inst, LocalSearch().solve(inst)).cost
    alns = check_solution(inst, ALNS(max_iterations=150).solve(inst, seed=1)).cost
    assert (alns.vehicles_used, alns.distance) < (ls.vehicles_used, ls.distance)


def test_stop_rules() -> None:
    inst = tangled()
    alns = ALNS(max_iterations=5)
    alns.solve(inst)
    assert alns.last_stats is not None
    assert (alns.last_stats.iterations, alns.last_stats.stopped_by) == (5, "iteration limit")

    alns = ALNS(max_no_improvement=10)
    alns.solve(inst)
    assert alns.last_stats is not None
    assert alns.last_stats.stopped_by == "no improvement"
    assert alns.last_stats.iterations >= 10

    alns = ALNS()
    alns.solve(inst, time_limit=0.0)
    assert alns.last_stats is not None
    assert (alns.last_stats.iterations, alns.last_stats.stopped_by) == (0, "time limit")

    alns = ALNS()  # no limit at all: stops after 1000 iterations without improvement
    alns.solve(inst)
    assert alns.last_stats is not None
    assert alns.last_stats.stopped_by == "no improvement"


def apart() -> Instance:
    """Two orders that cannot share a route: o2 must be picked up far away early, and o1
    delivered near the depot by the time o2 is."""
    return line_instance(
        [
            order("o1", 0.1, 0.05, dw=(0, 1000)),
            order("o2", 0.9, 0.95, pw=(900, 950), dw=(0, 1000)),
        ],
        [driver("a"), driver("b")],
    )


def test_fleet_stage_removes_routes_until_one_is_left() -> None:
    inst = line_instance(
        [order(f"o{k}", k / 10, k / 10 + 0.05) for k in range(4)],
        [driver(f"d{k}") for k in range(4)],
    )
    idx = inst.nodes
    one_each = build_solution(inst, [[idx.pickup(o), idx.delivery(o)] for o in range(4)], [])
    # Without local search, which would merge the routes before the fleet stage starts.
    alns = ALNS(
        hierarchical=True, max_iterations=60, local_search=False, construction=Given(one_each)
    )
    solution = alns.solve(inst)
    assert len(solution.routes) == 1
    stats = alns.last_stats
    assert stats is not None
    assert stats.fleet is not None
    fleet = stats.fleet
    # One attempt may save more than one vehicle: the cap is an upper bound.
    assert 1 <= fleet.removed == fleet.attempts <= 3
    assert fleet.stopped_by == "one vehicle"
    assert fleet.removed <= fleet.iterations <= 30
    vehicles = [s.vehicles for s in stats.best_history][: fleet.removed + 1]
    assert vehicles[0] == 4
    assert vehicles[-1] == 1
    assert vehicles == sorted(set(vehicles), reverse=True)


def test_fleet_stage_budget_and_patience() -> None:
    inst = apart()
    alns = ALNS(hierarchical=True, max_iterations=40, fleet_share=0.25, fleet_patience=1000)
    solution = alns.solve(inst)
    stats = alns.last_stats
    assert stats is not None
    assert stats.fleet is not None
    assert len(solution.routes) == 2
    fleet = stats.fleet
    assert (fleet.attempts, fleet.removed, fleet.iterations) == (1, 0, 10)
    assert fleet.stopped_by == "budget"
    assert (stats.iterations, stats.stopped_by) == (40, "iteration limit")

    # Each of the two routes is tried once, for 5 iterations.
    alns = ALNS(hierarchical=True, max_iterations=40, fleet_patience=5)
    alns.solve(inst)
    assert alns.last_stats is not None
    assert alns.last_stats.fleet is not None
    fleet = alns.last_stats.fleet
    assert (fleet.attempts, fleet.removed, fleet.iterations) == (2, 0, 10)
    assert fleet.stopped_by == "every route failed"

    alns = ALNS(hierarchical=True)
    alns.solve(inst, time_limit=0.0)
    assert alns.last_stats is not None
    assert alns.last_stats.fleet is not None
    assert (alns.last_stats.fleet.iterations, alns.last_stats.fleet.stopped_by) == (0, "budget")


def test_no_fleet_stage_without_the_hierarchical_objective() -> None:
    for alns in (
        ALNS(max_iterations=10),
        ALNS(hierarchical=True, fleet_share=0.0, max_iterations=10),
    ):
        alns.solve(apart())
        assert alns.last_stats is not None
        assert alns.last_stats.fleet is None
    with pytest.raises(ValueError, match="fleet_share"):
        ALNS(fleet_share=1.5)


def one_route_each(n: int) -> tuple[Instance, Given]:
    """n orders along a line that fit in one route, each given its own route."""
    inst = line_instance(
        [order(f"o{k}", k / 10, k / 10 + 0.05) for k in range(n)],
        [driver(f"d{k}") for k in range(n)],
    )
    idx = inst.nodes
    routes = [[idx.pickup(o), idx.delivery(o)] for o in range(n)]
    return inst, Given(build_solution(inst, routes, []))


def test_reheats_when_a_vehicle_is_saved() -> None:
    inst, start = one_route_each(6)
    # No fleet stage: the distance stage saves vehicles one destroy and repair at a time.
    alns = ALNS(
        hierarchical=True,
        max_iterations=30,
        local_search=False,
        fleet_share=0.0,
        construction=start,
        reheat_on_vehicle=True,
    )
    alns.solve(inst)
    stats = alns.last_stats
    assert stats is not None
    history = stats.best_history
    drops = [b.iteration for a, b in itertools.pairwise(history) if b.vehicles < a.vehicles]
    assert len(drops) >= 2
    assert [(r.iteration, r.reason) for r in stats.reheats] == [(i, "vehicle saved") for i in drops]

    # In the fleet stage the attempt after a success starts hot.
    inst, start = one_route_each(4)
    alns = ALNS(
        hierarchical=True,
        max_iterations=30,
        local_search=False,
        construction=start,
        reheat_on_vehicle=True,
    )
    alns.solve(inst)
    stats = alns.last_stats
    assert stats is not None
    assert stats.fleet is not None
    assert (stats.fleet.removed, stats.fleet.stopped_by) == (2, "one vehicle")
    # The second success leaves one vehicle, so no attempt follows it.
    assert [(r.iteration, r.reason) for r in stats.reheats] == [(1, "vehicle saved")]

    # The vehicle trigger is off by default, and never fires under the distance objective.
    for alns in (
        ALNS(hierarchical=True, max_iterations=30, local_search=False, construction=start),
        ALNS(max_iterations=30, local_search=False, construction=start, reheat_on_vehicle=True),
    ):
        alns.solve(inst)
        assert alns.last_stats is not None
        assert alns.last_stats.reheats == []


def test_reheats_after_no_improvement() -> None:
    inst = apart()
    alns = ALNS(hierarchical=True, max_iterations=40, fleet_share=0.0, reheat_after=7)
    alns.solve(inst)
    stats = alns.last_stats
    assert stats is not None
    assert stats.reheats
    assert {r.reason for r in stats.reheats} == {"no improvement"}
    # Each reheat comes 7 iterations after the last new best or reheat, and restarts
    # the temperature from the best solution, as at the start of the run.
    bests = {b.iteration: b.distance for b in stats.best_history}
    last, distance = 0, bests[0]
    for reheat in stats.reheats:
        found = [i for i in bests if last < i <= reheat.iteration]
        if found:
            last, distance = max(found), bests[max(found)]
        assert reheat.iteration == last + 7
        assert reheat.temperature == pytest.approx(0.05 * distance / math.log(2))
        last = reheat.iteration

    # Each reheat cools to end_ratio within its window. The trace (every iteration
    # here) holds the temperature before that iteration's cooling step.
    alns = ALNS(hierarchical=True, max_iterations=40, fleet_share=0.0, reheat_after=7, segment=1)
    alns.solve(inst)
    stats = alns.last_stats
    assert stats is not None
    temperature = {t[0]: t[4] for t in stats.trace}
    for reheat in stats.reheats:
        if reheat.iteration + 7 <= 40:
            cooled = temperature[reheat.iteration + 7]
            assert cooled == pytest.approx(reheat.temperature * 0.01 ** (6 / 7))

    alns = ALNS(max_iterations=40, reheat_after=7)
    alns.solve(inst)
    assert alns.last_stats is not None
    assert alns.last_stats.reheats == []
    with pytest.raises(ValueError, match="reheat_after"):
        ALNS(reheat_after=0)


def test_segments_adapt_weights_and_record_a_trace() -> None:
    inst = line_instance([order(f"o{k}", k / 10, k / 10 + 0.05) for k in range(6)])
    alns = ALNS(max_iterations=60, segment=20)
    alns.solve(inst)
    stats = alns.last_stats
    assert stats is not None
    assert [t[0] for t in stats.trace] == [20, 40, 60]
    assert all(t[4] > 0 for t in stats.trace)  # temperature
    temperatures = [t[4] for t in stats.trace]
    assert temperatures == sorted(temperatures, reverse=True)
    weights = [op.weight for op in stats.destroy.values()]
    assert weights != [1.0] * len(weights)


def test_custom_operators_and_validation() -> None:
    alns = ALNS(destroy=[RandomRemoval()], repair=[RegretInsertion(2)], max_iterations=10)
    alns.solve(tangled())
    assert alns.last_stats is not None
    assert list(alns.last_stats.destroy) == ["random"]
    assert list(alns.last_stats.repair) == ["regret2"]
    with pytest.raises(ValueError, match="at least one destroy"):
        ALNS(destroy=[])


def test_empty_problem() -> None:
    inst = line_instance([])
    solution = ALNS(max_iterations=10).solve(inst)
    assert solution.routes == ()


def test_registry() -> None:
    alns = get_solver("alns")
    assert isinstance(alns, ALNS)
    assert (alns.name, alns.hierarchical) == ("alns", False)
    vehicles = get_solver("alns-vehicles")
    assert isinstance(vehicles, ALNS)
    assert (vehicles.name, vehicles.hierarchical) == ("alns-vehicles", True)
    assert (vehicles.reheat_after, vehicles.reheat_on_vehicle) == (250, False)
