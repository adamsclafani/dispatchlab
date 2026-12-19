import random

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from dispatchlab.feasibility import IncrementalEvaluator
from dispatchlab.instance import Instance
from dispatchlab.solvers import GreedyInsertion
from dispatchlab.solvers.alns.context import Context
from dispatchlab.solvers.alns.destroy import (
    DestroyOperator,
    RandomRemoval,
    RouteRemoval,
    ShawRemoval,
    WorstRemoval,
)
from dispatchlab.solvers.alns.solution import Objective, Working
from tests.helpers import driver, line_instance, order
from tests.strategies import random_instances

PROPERTY = settings(max_examples=150, deadline=None, suppress_health_check=[HealthCheck.too_slow])

DESTROYS: list[DestroyOperator] = [RandomRemoval(), WorstRemoval(), ShawRemoval(), RouteRemoval()]


def working(instance: Instance, seed: int = 0) -> tuple[Context, Working]:
    ev = IncrementalEvaluator(instance)
    ctx = Context(ev, Objective.for_instance(instance), random.Random(seed))
    return ctx, Working.from_solution(ev, GreedyInsertion().solve(instance))


@pytest.mark.parametrize("destroy", DESTROYS, ids=lambda d: d.name)
@PROPERTY
@given(
    instance=random_instances(max_orders=8, min_drivers=2, max_drivers=3, loose=True),
    q=st.integers(0, 10),
    seed=st.integers(0, 2**32),
)
def test_removes_distinct_assigned_orders(
    destroy: DestroyOperator, instance: Instance, q: int, seed: int
) -> None:
    ctx, sol = working(instance, seed)
    where = sol.order_route()
    chosen = destroy(sol, ctx, q)
    assert len(chosen) == len(set(chosen))
    assert set(chosen) <= set(where)
    if destroy.name == "route":
        routes = {where[o] for o in chosen}
        assert len(routes) <= 1
        assert chosen or not where
        if chosen:
            (r,) = routes
            assert set(chosen) == {o for o, s in where.items() if s == r}
    else:
        assert len(chosen) == min(q, len(where))
    ctx2, sol2 = working(instance, seed)
    assert destroy(sol2, ctx2, q) == chosen  # same seed, same choice


def test_worst_removal_takes_the_detour_first() -> None:
    # o2 sends the driver from 0.1 out to 1.0 and back: removing it saves the most.
    inst = line_instance([order("o1", 0.1, 0.2), order("o2", 1.0, 1.0), order("o3", 0.3, 0.4)])
    ctx, sol = working(inst)
    assert WorstRemoval(p=1e9)(sol, ctx, 1) == [1]


def test_shaw_removal_takes_related_orders() -> None:
    # Two clusters far apart; with a very greedy p, Shaw stays in the first order's cluster.
    near = [order(f"a{k}", 0.1 + k / 100, 0.2 + k / 100) for k in range(3)]
    far = [order(f"b{k}", 1.5 + k / 100, 1.6 + k / 100) for k in range(3)]
    inst = line_instance(near + far, [driver("d1"), driver("d2", depot=1.5)])
    for seed in range(5):
        ctx, sol = working(inst, seed)
        chosen = ShawRemoval(p=1e9)(sol, ctx, 3)
        assert len({o < 3 for o in chosen}) == 1, chosen


def test_nothing_to_remove_from_empty_routes() -> None:
    inst = line_instance([order("heavy", 0.1, 0.2, load={"weight_kg": 500})])
    ctx, sol = working(inst)
    assert sol.unassigned == {0}
    for destroy in DESTROYS:
        assert destroy(sol, ctx, 3) == []
