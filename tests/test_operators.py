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
from hypothesis import strategies as st

from dispatchlab.feasibility import RouteEvaluator, check_solution
from dispatchlab.instance import Instance
from dispatchlab.solvers import GreedyInsertion
from dispatchlab.solvers.localsearch import (
    Bound,
    CrossExchange,
    Move,
    Operator,
    PairRelocate,
    PairSwap,
    SearchState,
    StopRelocate,
    TwoOpt,
)
from dispatchlab.solvers.localsearch.state import order_positions
from tests.helpers import driver, line_instance, order
from tests.strategies import random_instances, random_routes

PROPERTY = settings(max_examples=200, deadline=None, suppress_health_check=[HealthCheck.too_slow])

Routes = tuple[tuple[int, tuple[int, ...]], ...]
Neighbors = Callable[[SearchState], Iterator[Routes]]
"""Brute force: every candidate neighbor of an operator, feasible or not."""

OPERATORS: dict[str, Operator] = {
    "relocate": PairRelocate(),
    "swap": PairSwap(),
    "2opt": TwoOpt(),
    "cross": CrossExchange(max_stops=4),
    "stop": StopRelocate(),
}


def greedy_state(instance: Instance) -> SearchState:
    return SearchState.from_solution(instance, GreedyInsertion().solve(instance))


@st.composite
def states(draw: st.DrawFn, max_orders: int) -> SearchState:
    """A greedy or a random feasible solution of a random instance."""
    loose = draw(st.booleans())
    instance = draw(
        random_instances(max_orders=max_orders, min_drivers=2, max_drivers=3, loose=loose)
    )
    if draw(st.booleans()):
        return greedy_state(instance)
    rnd = draw(st.randoms(use_true_random=False))
    return SearchState(instance, random_routes(instance, rnd))


def stops(state: SearchState) -> list[list[int]]:
    return [r.route for r in state.routes]


# --- brute-force neighborhoods ------------------------------------------------------


def removable(state: SearchState) -> Iterator[tuple[int, int, int, list[int]]]:
    """(route, pickup, delivery, rest) for each order whose route stays feasible without it."""
    full = RouteEvaluator(state.instance)
    for r, route in enumerate(state.routes):
        for a, b in order_positions(route):
            p, d = route.path[a], route.path[b]
            rest = [n for n in route.route if n not in (p, d)]
            if not rest or full.is_feasible(r, rest):
                yield r, p, d, rest


def insertions(route: list[int], p: int, d: int) -> Iterator[tuple[int, ...]]:
    for i in range(len(route) + 1):
        for j in range(i, len(route) + 1):
            yield (*route[:i], p, *route[i:j], d, *route[j:])


def relocate_neighbors(state: SearchState) -> Iterator[Routes]:
    current = stops(state)
    for r, p, d, rest in removable(state):
        for s in range(len(current)):
            target = rest if s == r else current[s]
            for new in insertions(target, p, d):
                if s != r:
                    yield ((r, tuple(rest)), (s, new))
                elif list(new) != current[r]:
                    yield ((r, new),)


def in_order(route: list[int]) -> bool:
    """Every delivery comes after its pickup (pickups are even, deliveries odd)."""
    seen: set[int] = set()
    for node in route:
        if node & 1 and node ^ 1 not in seen:
            return False
        seen.add(node)
    return True


def two_opt_neighbors(state: SearchState) -> Iterator[Routes]:
    for r, route in enumerate(stops(state)):
        for a in range(len(route)):
            for b in range(a + 2, len(route) + 1):
                new = route[:a] + route[a:b][::-1] + route[b:]
                if in_order(new):
                    yield ((r, tuple(new)),)


def whole_orders(segment: list[int]) -> bool:
    return all(node ^ 1 in segment for node in segment)


def cross_neighbors(state: SearchState, max_stops: int = 4) -> Iterator[Routes]:
    def segments(route: list[int]) -> list[tuple[int, int]]:
        """Half-open ranges, including empty ones, of whole orders only."""
        n = len(route)
        return [
            (a, b)
            for a in range(n + 1)
            for b in range(a, min(a + max_stops, n) + 1)
            if whole_orders(route[a:b])
        ]

    current = stops(state)
    for r, first in enumerate(current):
        for s in range(r + 1, len(current)):
            second = current[s]
            for a1, b1 in segments(first):
                for a2, b2 in segments(second):
                    if a1 == b1 and a2 == b2:
                        continue
                    new1 = first[:a1] + second[a2:b2] + first[b1:]
                    new2 = second[:a2] + first[a1:b1] + second[b2:]
                    yield ((r, tuple(new1)), (s, tuple(new2)))


def stop_neighbors(state: SearchState) -> Iterator[Routes]:
    for r, route in enumerate(stops(state)):
        for a, x in enumerate(route):
            rest = route[:a] + route[a + 1 :]
            for c in range(len(rest) + 1):
                new = [*rest[:c], x, *rest[c:]]
                if new != route and in_order(new):
                    yield ((r, tuple(new)),)


BRUTE_FORCE: dict[str, Neighbors] = {
    "relocate": relocate_neighbors,
    "2opt": two_opt_neighbors,
    "cross": cross_neighbors,
    "stop": stop_neighbors,
}


# --- properties ---------------------------------------------------------------------


@pytest.mark.parametrize("name", list(OPERATORS))
@PROPERTY
@given(state=states(max_orders=8))
def test_every_move_is_feasible_and_its_delta_is_exact(name: str, state: SearchState) -> None:
    instance = state.instance
    before = state.to_solution()
    base = check_solution(instance, before).cost.distance
    for k, move in enumerate(OPERATORS[name].moves(state, Bound(float("inf")))):
        if k == 60:
            break
        assert move.operator == name
        assert len({r for r, _ in move.routes}) == len(move.routes)
        trial = SearchState(instance, stops(state))
        trial.apply(move)
        after = trial.to_solution()
        report = check_solution(instance, after)
        # The checker reports lost, duplicated, split and out-of-order orders.
        assert report.is_feasible, [v.message for v in report.violations]
        assert after.assigned_order_ids() == before.assigned_order_ids()
        assert after.unassigned == before.unassigned
        assert move.delta == pytest.approx(report.cost.distance - base, abs=1e-6)
        assert trial.distance == pytest.approx(report.cost.distance, abs=1e-6)


@pytest.mark.parametrize("name", list(BRUTE_FORCE))
@PROPERTY
@given(state=states(max_orders=6))
def test_moves_are_exactly_the_feasible_neighbors(name: str, state: SearchState) -> None:
    full = RouteEvaluator(state.instance)

    def feasible(neighbor: Routes) -> bool:
        return all(not new or full.is_feasible(r, new) for r, new in neighbor)

    expected = {n for n in BRUTE_FORCE[name](state) if feasible(n)}
    # Different moves may reach the same neighbor (moving o1 after o2 or o2 before o1).
    found = {m.routes for m in OPERATORS[name].moves(state, Bound(float("inf")))}
    assert found == expected


@PROPERTY
@given(state=states(max_orders=6))
def test_swap_finds_the_best_exchange_of_every_pair(state: SearchState) -> None:
    full = RouteEvaluator(state.instance)

    def cheapest(r: int, route: list[int], p: int, d: int) -> float | None:
        lengths = [
            s.distance
            for new in insertions(route, p, d)
            if (s := full.evaluate(r, list(new))).feasible
        ]
        return min(lengths, default=None)

    expected: dict[tuple[int, int], float] = {}
    candidates = list(removable(state))
    for r, p1, d1, rest1 in candidates:
        for s, p2, d2, rest2 in candidates:
            if r >= s:
                continue
            into_r, into_s = cheapest(r, rest1, p2, d2), cheapest(s, rest2, p1, d1)
            if into_r is not None and into_s is not None:
                old = state.routes[r].distance + state.routes[s].distance
                expected[p1, p2] = into_r + into_s - old

    found: dict[tuple[int, int], float] = {}
    for move in PairSwap().moves(state, Bound(float("inf"))):
        (r, new_r), (s, new_s) = move.routes
        (p1,) = {n for n in state.routes[r].route if n % 2 == 0} - set(new_r)
        (p2,) = {n for n in state.routes[s].route if n % 2 == 0} - set(new_s)
        assert (p1, p2) not in found
        found[p1, p2] = move.delta
    assert found.keys() == expected.keys()
    for key, delta in found.items():
        assert delta == pytest.approx(expected[key], abs=1e-6)


@pytest.mark.parametrize("name", list(OPERATORS))
@PROPERTY
@given(state=states(max_orders=6))
def test_bound_filters_moves(name: str, state: SearchState) -> None:
    every = list(OPERATORS[name].moves(state, Bound(float("inf"))))
    improving = list(OPERATORS[name].moves(state, Bound(0.0)))
    assert improving == [m for m in every if m.delta < 0]


@pytest.mark.parametrize("name", list(OPERATORS))
@PROPERTY
@given(state=states(max_orders=6))
def test_moves_respect_a_bound_lowered_while_scanning(name: str, state: SearchState) -> None:
    bound = Bound(float("inf"))
    for move in OPERATORS[name].moves(state, bound):
        assert move.delta < bound.value
        bound.value = move.delta


@pytest.mark.parametrize("name", list(OPERATORS))
@PROPERTY
@given(state=states(max_orders=6))
def test_no_new_routes_when_they_are_not_allowed(name: str, state: SearchState) -> None:
    locked = SearchState(state.instance, stops(state), allow_new_routes=False)
    for move in OPERATORS[name].moves(locked, Bound(float("inf"))):
        for r, new in move.routes:
            assert not new or len(locked.routes[r]), f"{name} opened route {r}"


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
