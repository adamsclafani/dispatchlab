import random

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from dispatchlab.feasibility import IncrementalEvaluator, check_solution
from dispatchlab.instance import Instance
from dispatchlab.solvers import GreedyInsertion
from dispatchlab.solvers.alns.context import Context
from dispatchlab.solvers.alns.repair import Insertion, RegretInsertion, candidate_routes
from dispatchlab.solvers.alns.solution import Objective, Working, distance_bound
from tests.helpers import driver, line_instance, order
from tests.strategies import random_instances

PROPERTY = settings(max_examples=150, deadline=None, suppress_health_check=[HealthCheck.too_slow])

REPAIRS = [
    RegretInsertion(1),
    RegretInsertion(2),
    RegretInsertion(3),
    RegretInsertion(1, noise=True),
    RegretInsertion(3, noise=True),
]

instances = st.one_of(
    random_instances(max_orders=8, max_drivers=3),
    random_instances(max_orders=8, min_drivers=2, max_drivers=4, loose=True),
)


def context(instance: Instance, *, hierarchical: bool = False, seed: int = 0) -> Context:
    ev = IncrementalEvaluator(instance)
    objective = Objective.for_instance(instance, hierarchical=hierarchical)
    return Context(ev, objective, random.Random(seed))


def greedy_working(ctx: Context) -> Working:
    return Working.from_solution(ctx.ev, GreedyInsertion().solve(ctx.instance))


def assert_valid(ctx: Context, sol: Working) -> None:
    solution = sol.to_solution()
    report = check_solution(ctx.instance, solution)
    assert report.is_feasible, [v.message for v in report.violations]
    assert report.cost.distance == pytest.approx(sol.distance)
    assert report.cost.vehicles_used == sol.vehicles
    assert {ctx.instance.nodes.order_pos[o] for o in solution.unassigned} == sol.unassigned


def assert_nothing_else_fits(ctx: Context, sol: Working) -> None:
    idx = ctx.instance.nodes
    for o in sol.unassigned:
        for route in sol.routes:
            assert next(route.pair_insertions(idx.pickup(o), idx.delivery(o)), None) is None


@PROPERTY
@given(instance=instances)
def test_round_trip_through_a_solution(instance: Instance) -> None:
    ctx = context(instance)
    solution = GreedyInsertion().solve(instance)
    sol = Working.from_solution(ctx.ev, solution)
    assert sol.to_solution() == solution
    assert_valid(ctx, sol)


@pytest.mark.parametrize("repair", REPAIRS, ids=lambda r: r.name)
@PROPERTY
@given(instance=instances, data=st.data())
def test_remove_then_repair_stays_feasible_and_complete(
    repair: RegretInsertion, instance: Instance, data: st.DataObject
) -> None:
    ctx = context(instance, hierarchical=data.draw(st.booleans()), seed=data.draw(st.integers()))
    sol = greedy_working(ctx)
    assigned = sorted(sol.order_route())
    removed = data.draw(st.lists(st.sampled_from(assigned), unique=True)) if assigned else []
    sol.remove(removed)
    assert set(removed) <= sol.unassigned
    assert_valid(ctx, sol)
    repair(sol, ctx)
    assert_valid(ctx, sol)
    assert_nothing_else_fits(ctx, sol)


@pytest.mark.parametrize("repair", REPAIRS, ids=lambda r: r.name)
@PROPERTY
@given(instance=instances, data=st.data())
def test_repair_respects_the_vehicle_cap(
    repair: RegretInsertion, instance: Instance, data: st.DataObject
) -> None:
    ctx = context(instance, hierarchical=data.draw(st.booleans()), seed=data.draw(st.integers()))
    sol = greedy_working(ctx)
    assigned = sorted(sol.order_route())
    removed = data.draw(st.lists(st.sampled_from(assigned), unique=True)) if assigned else []
    sol.remove(removed)
    before = sol.vehicles
    ctx.max_vehicles = data.draw(st.integers(0, instance.nodes.n_drivers))
    repair(sol, ctx)
    assert_valid(ctx, sol)
    assert sol.vehicles <= max(before, ctx.max_vehicles)
    # Whatever is left fits in no used route, nor in an empty one while below the cap.
    idx = instance.nodes
    open_ok = sol.vehicles < ctx.max_vehicles
    for o in sol.unassigned:
        for route in sol.routes:
            if len(route) or open_ok:
                assert next(route.pair_insertions(idx.pickup(o), idx.delivery(o)), None) is None


@pytest.mark.parametrize("repair", REPAIRS, ids=lambda r: r.name)
@PROPERTY
@given(instance=instances)
def test_repair_builds_a_solution_from_scratch(repair: RegretInsertion, instance: Instance) -> None:
    ctx = context(instance)
    sol = Working(ctx.ev, [ctx.ev.route(r, []) for r in range(instance.nodes.n_drivers)], [])
    sol.unassigned = set(range(instance.nodes.n_orders))
    repair(sol, ctx)
    assert_valid(ctx, sol)
    assert_nothing_else_fits(ctx, sol)


def test_objective_is_lexicographic() -> None:
    inst = line_instance([order("o1", 0.1, 0.2), order("o2", 1.0, 2.0)], [driver("a"), driver("b")])
    bound = distance_bound(inst)
    # 5 legs at most (2 per order plus 1 per driver), none longer than 2000 m.
    assert bound == 6 * 2000 + 1
    flat = Objective.for_instance(inst)
    assert flat.vehicle_cost == 0
    assert flat(0, 2, 1) > flat(bound - 1, 2, 0)
    lex = Objective.for_instance(inst, hierarchical=True)
    assert lex(bound - 1, 1, 0) < lex(0, 2, 0)
    assert lex(bound - 1, 2, 0) < lex(0, 0, 1)
    assert Objective.for_instance(inst, unassigned_penalty=5.0).unassigned_penalty == 5.0


def test_identical_drivers_share_one_empty_candidate_route() -> None:
    inst = line_instance(
        [order("o1", 0.1, 0.2)],
        [driver("a"), driver("b"), driver("c", depot=1.0), driver("d")],
    )
    ctx = context(inst)
    assert ctx.group == (0, 0, 2, 0)
    sol = Working(ctx.ev, [ctx.ev.route(r, []) for r in range(4)], [0])
    assert candidate_routes(sol, ctx) == [0, 2]
    sol.insert(0, 0, 0, 0)
    assert candidate_routes(sol, ctx) == [0, 1, 2]
    ctx.max_vehicles = 1
    assert candidate_routes(sol, ctx) == [0]


def test_regret_choice_rule() -> None:
    table = {
        1: {0: Insertion(10.0, 0, 0, 0), 1: Insertion(50.0, 1, 0, 0)},
        2: {0: Insertion(5.0, 0, 0, 0), 1: Insertion(6.0, 1, 0, 0)},
        3: {0: Insertion(20.0, 0, 0, 0)},
        4: {},
    }
    # Greedy takes the cheapest insertion overall.
    assert RegretInsertion(1)._choose([1, 2, 3, 4], table) == (2, table[2][0])
    # Regret-2 first places the order with fewer than 2 options, then the largest regret.
    assert RegretInsertion(2)._choose([1, 2, 3, 4], table) == (3, table[3][0])
    assert RegretInsertion(2)._choose([1, 2, 4], table) == (1, table[1][0])
    assert RegretInsertion(2)._choose([4], table) is None


def test_noise_is_seeded() -> None:
    inst = line_instance([order(f"o{k}", k / 10, k / 10 + 0.05) for k in range(6)])

    def run(seed: int) -> Working:
        ctx = context(inst, seed=seed)
        sol = greedy_working(ctx)
        sol.remove(range(6))
        RegretInsertion(2, noise=True)(sol, ctx)
        return sol

    assert run(1).key() == run(1).key()


def test_name_and_validation() -> None:
    assert [r.name for r in REPAIRS] == [
        "greedy",
        "regret2",
        "regret3",
        "greedy+noise",
        "regret3+noise",
    ]
    with pytest.raises(ValueError, match="at least 1"):
        RegretInsertion(0)
