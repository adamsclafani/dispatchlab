"""Property tests for the local search operators.

Every operator is checked two ways on random instances, starting from greedy solutions:

* soundness: each yielded move, once applied, passes the M1 checker, keeps every order
  exactly once with its pickup first on one route, and its delta equals the difference
  of the checker's recomputed distances;
* completeness: the operator yields exactly the feasible neighbors that a brute-force
  enumeration finds with the full route evaluator.
"""

from collections.abc import Callable, Iterator

import pytest
from hypothesis import HealthCheck, given, settings

from dispatchlab.feasibility import RouteEvaluator, check_solution
from dispatchlab.instance import Instance
from dispatchlab.solvers import GreedyInsertion
from dispatchlab.solvers.localsearch import Bound, Move, Operator, PairRelocate, SearchState
from dispatchlab.solvers.localsearch.state import order_positions
from tests.helpers import driver, line_instance, order
from tests.strategies import random_instances

PROPERTY = settings(max_examples=200, deadline=None, suppress_health_check=[HealthCheck.too_slow])

Routes = tuple[tuple[int, tuple[int, ...]], ...]
Neighbors = Callable[[SearchState], Iterator[Routes]]
"""Brute force: every candidate neighbor of an operator, feasible or not."""

OPERATORS: dict[str, Operator] = {"relocate": PairRelocate()}


def greedy_state(instance: Instance) -> SearchState:
    return SearchState.from_solution(instance, GreedyInsertion().solve(instance))


def stops(state: SearchState) -> list[list[int]]:
    return [r.route for r in state.routes]


# --- brute-force neighborhoods ------------------------------------------------------


def relocate_neighbors(state: SearchState) -> Iterator[Routes]:
    current = stops(state)
    for r, route in enumerate(state.routes):
        for a, b in order_positions(route):
            p, d = route.path[a], route.path[b]
            rest = [n for n in current[r] if n not in (p, d)]
            for s in range(len(current)):
                target = rest if s == r else current[s]
                for i in range(len(target) + 1):
                    for j in range(i, len(target) + 1):
                        new = (*target[:i], p, *target[i:j], d, *target[j:])
                        if s == r:
                            if list(new) != current[r]:
                                yield ((r, new),)
                        else:
                            yield ((r, tuple(rest)), (s, new))


BRUTE_FORCE: dict[str, Neighbors] = {"relocate": relocate_neighbors}


# --- properties ---------------------------------------------------------------------


@pytest.mark.parametrize("name", list(OPERATORS))
@PROPERTY
@given(instance=random_instances(max_orders=8, max_drivers=3))
def test_every_move_is_feasible_and_its_delta_is_exact(name: str, instance: Instance) -> None:
    state = greedy_state(instance)
    before = state.to_solution()
    base = check_solution(instance, before).cost.distance
    for k, move in enumerate(OPERATORS[name].moves(state, Bound(float("inf")))):
        if k == 60:
            break
        assert move.operator == name
        assert len({r for r, _ in move.routes}) == len(move.routes)
        trial = greedy_state(instance)
        trial.apply(move)
        after = trial.to_solution()
        report = check_solution(instance, after)
        # The checker reports lost, duplicated, split and out-of-order orders.
        assert report.is_feasible, [v.message for v in report.violations]
        assert after.assigned_order_ids() == before.assigned_order_ids()
        assert after.unassigned == before.unassigned
        assert move.delta == pytest.approx(report.cost.distance - base, abs=1e-6)
        assert trial.distance == pytest.approx(report.cost.distance, abs=1e-6)


@pytest.mark.parametrize("name", list(OPERATORS))
@PROPERTY
@given(instance=random_instances(max_orders=6, max_drivers=3))
def test_moves_are_exactly_the_feasible_neighbors(name: str, instance: Instance) -> None:
    state = greedy_state(instance)
    full = RouteEvaluator(instance)

    def feasible(neighbor: Routes) -> bool:
        return all(not new or full.is_feasible(r, new) for r, new in neighbor)

    expected = {n for n in BRUTE_FORCE[name](state) if feasible(n)}
    # Different moves may reach the same neighbor (moving o1 after o2 or o2 before o1).
    found = {m.routes for m in OPERATORS[name].moves(state, Bound(float("inf")))}
    assert found == expected


@pytest.mark.parametrize("name", list(OPERATORS))
@PROPERTY
@given(instance=random_instances(max_orders=6, max_drivers=3))
def test_bound_filters_moves(name: str, instance: Instance) -> None:
    state = greedy_state(instance)
    every = list(OPERATORS[name].moves(state, Bound(float("inf"))))
    improving = list(OPERATORS[name].moves(state, Bound(0.0)))
    assert improving == [m for m in every if m.delta < 0]


# --- examples -----------------------------------------------------------------------


def state_of(instance: Instance, routes: list[list[tuple[int, str]]]) -> SearchState:
    """Routes given as (order, "p" or "d") stops."""
    idx = instance.nodes
    return SearchState(
        instance,
        [[idx.pickup(o) if kind == "p" else idx.delivery(o) for o, kind in r] for r in routes],
    )


def best(moves: Iterator[Move]) -> Move:
    return min(moves, key=lambda m: m.delta)


def test_relocate_moves_an_order_to_the_driver_next_to_it() -> None:
    inst = line_instance(
        [order("o1", 0.1, 0.2), order("o2", 1.1, 1.2)],
        [driver("near0", depot=0.0), driver("near1", depot=1.0)],
    )
    state = state_of(inst, [[(0, "p"), (1, "p"), (1, "d"), (0, "d")], []])
    move = best(PairRelocate().moves(state, Bound(0.0)))
    state.apply(move)
    assert [r.route for r in state.routes] == [
        [inst.nodes.pickup(0), inst.nodes.delivery(0)],
        [inst.nodes.pickup(1), inst.nodes.delivery(1)],
    ]
    assert state.distance == pytest.approx(400 + 400)
