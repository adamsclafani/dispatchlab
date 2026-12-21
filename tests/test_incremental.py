import random

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from dispatchlab.feasibility import RouteEvaluator
from dispatchlab.feasibility.incremental import IncrementalEvaluator, RouteState
from dispatchlab.instance import Instance
from dispatchlab.solvers import GreedyInsertion
from tests.helpers import driver, line_instance, order
from tests.strategies import random_instances

PROPERTY = settings(max_examples=300, deadline=None, suppress_health_check=[HealthCheck.too_slow])


def greedy_routes(instance: Instance) -> list[list[int]]:
    idx = instance.nodes
    routes: list[list[int]] = [[] for _ in range(idx.n_drivers)]
    for route in GreedyInsertion().solve(instance).routes:
        routes[idx.driver_pos[route.driver_id]] = [idx.node_for(s) for s in route.stops]
    return routes


def perturb(instance: Instance, route: list[int], rnd: random.Random) -> list[int]:
    """A random route with complete pairs, pickups first, made by editing ``route``."""
    idx = instance.nodes
    new = list(route)
    for o in range(idx.n_orders):
        p, d = idx.pickup(o), idx.delivery(o)
        if p in new and rnd.random() < 0.3:
            new.remove(p)
            new.remove(d)
        elif p not in new and rnd.random() < 0.3:
            i = rnd.randint(0, len(new))
            j = rnd.randint(i, len(new))
            new[j:j] = [d]
            new[i:i] = [p]
    for _ in range(rnd.randint(0, 3)):  # swap neighbors unless that breaks precedence
        if len(new) >= 2:
            a = rnd.randrange(len(new) - 1)
            if new[a] ^ 1 != new[a + 1]:
                new[a], new[a + 1] = new[a + 1], new[a]
    return new


def as_splice(
    old_path: list[int], new_path: list[int], rnd: random.Random
) -> tuple[int, list[int], int]:
    """``(i, middle, k)`` with ``new_path == old_path[:i+1] + middle + old_path[k:]``.

    The common prefix and suffix are cut back at random so the join is exercised at
    every position, not only where the paths first differ.
    """
    limit = min(len(old_path), len(new_path))
    prefix = 1
    while prefix < limit - 1 and old_path[prefix] == new_path[prefix]:
        prefix += 1
    suffix = 1
    while prefix + suffix < limit and old_path[-1 - suffix] == new_path[-1 - suffix]:
        suffix += 1
    prefix, suffix = rnd.randint(1, prefix), rnd.randint(1, suffix)
    i, k = prefix - 1, len(old_path) - suffix
    return i, new_path[prefix : len(new_path) - suffix], k


@PROPERTY
@given(
    random_instances(max_orders=9, max_drivers=2, pinned=True), st.randoms(use_true_random=False)
)
def test_splice_agrees_with_the_full_evaluator(instance: Instance, rnd: random.Random) -> None:
    full = RouteEvaluator(instance)
    fast = IncrementalEvaluator(instance)
    for r, route in enumerate(greedy_routes(instance)):
        state = fast.route(r, route)
        for _ in range(5):
            new = perturb(instance, route, rnd)
            i, middle, k = as_splice(list(state.path), [r, *new, fast.n_drivers + r], rnd)
            schedule = full.evaluate(r, new)
            assert state.splice_feasible(i, middle, k) == (not new or schedule.feasible)
            new_distance = schedule.distance if new else 0.0
            assert state.splice_delta(i, middle, k) == pytest.approx(
                new_distance - state.distance, abs=1e-6
            )


@PROPERTY
@given(
    random_instances(max_orders=9, max_drivers=2, pinned=True), st.randoms(use_true_random=False)
)
def test_route_state_accepts_exactly_the_feasible_routes(
    instance: Instance, rnd: random.Random
) -> None:
    full = RouteEvaluator(instance)
    fast = IncrementalEvaluator(instance)
    for r, route in enumerate(greedy_routes(instance)):
        new = perturb(instance, route, rnd)
        schedule = full.evaluate(r, new)
        if not new:  # the checker does not simulate empty routes
            assert fast.route(r, new).distance == 0
        elif schedule.feasible:
            state = fast.route(r, new)
            assert state.route == new
            assert state.depart[-1] == pytest.approx(schedule.end_arrival)
            assert state.cum_dist[-1] == pytest.approx(schedule.distance)
        else:
            with pytest.raises(ValueError, match=r"infeasible|capacity"):
                fast.route(r, new)


@PROPERTY
@given(random_instances(max_orders=9, max_drivers=2, pinned=True))
def test_pair_insertions_are_exactly_the_feasible_ones(instance: Instance) -> None:
    idx = instance.nodes
    full = RouteEvaluator(instance)
    fast = IncrementalEvaluator(instance)
    for r, route in enumerate(greedy_routes(instance)):
        state = fast.route(r, route)
        for o in range(idx.n_orders):
            p, d = idx.pickup(o), idx.delivery(o)
            if p in route:
                continue
            found = {(i, j): delta for delta, i, j in state.pair_insertions(p, d)}
            lower = state.pair_insertion_lower_bound(p, d)
            for i in range(len(route) + 1):
                for j in range(i, len(route) + 1):
                    new = [*route[:i], p, *route[i:j], d, *route[j:]]
                    assert lower <= full.evaluate(r, new).distance - state.distance
            best = state.best_pair_insertion(p, d)
            if found:
                assert best == min((delta, i, j) for (i, j), delta in found.items())
            else:
                assert best is None
            expected = {}
            for i in range(len(route) + 1):
                for j in range(i, len(route) + 1):
                    new = [*route[:i], p, *route[i:j], d, *route[j:]]
                    schedule = full.evaluate(r, new)
                    if schedule.feasible:
                        expected[i, j] = schedule.distance - state.distance
            assert found.keys() == expected.keys()
            for key, delta in found.items():
                assert delta == pytest.approx(expected[key], abs=1e-6)


def test_pair_insertions_skip_candidates_above_the_bound() -> None:
    inst = line_instance([order("o1", 0.1, 0.2), order("o2", 0.5, 0.6)])
    idx = inst.nodes
    state = IncrementalEvaluator(inst).route(0, [idx.pickup(0), idx.delivery(0)])
    p, d = idx.pickup(1), idx.delivery(1)
    every = list(state.pair_insertions(p, d))
    cheap = list(state.pair_insertions(p, d, max_delta=801.0))
    assert cheap == [c for c in every if c[0] < 801.0]
    assert cheap
    assert len(cheap) < len(every)


def test_infeasible_route_is_rejected() -> None:
    inst = line_instance([order("o1", 0.1, 0.2, dw=(0, 50))])
    idx = inst.nodes
    with pytest.raises(ValueError, match="infeasible at position 2"):
        IncrementalEvaluator(inst).route(0, [idx.pickup(0), idx.delivery(0)])


def test_emptying_a_route_is_feasible_and_saves_its_distance() -> None:
    # The break cannot be taken on an empty route, but an empty route is not driven.
    inst = line_instance([order("o1", 0.1, 0.2)], [driver("d1", breaks=[(0, 10, 60)])])
    idx = inst.nodes
    state = IncrementalEvaluator(inst).route(0, [idx.pickup(0), idx.delivery(0)])
    assert len(state) == 2
    assert state.splice_feasible(0, [], 3)
    assert state.splice_delta(0, [], 3) == pytest.approx(-400)


def test_join_waits_for_a_pending_break_to_settle() -> None:
    # Earliest policy: the break (window 1000-1200) is taken after the last stop. Moving
    # o1's delivery later shifts the break, and the check must follow the suffix until
    # it settles.
    inst = line_instance(
        [order("o1", 0.1, 0.2), order("o2", 0.3, 0.4, pw=(900, 2000))],
        [driver("d1", breaks=[(1000, 1200, 100)])],
        break_policy="earliest",
    )
    idx = inst.nodes
    p1, d1, p2, d2 = idx.pickup(0), idx.delivery(0), idx.pickup(1), idx.delivery(1)
    state: RouteState = IncrementalEvaluator(inst).route(0, [p1, d1, p2, d2])
    full = RouteEvaluator(inst)
    assert state.splice_feasible(1, [p2, d1], 4) == full.is_feasible(0, [p1, p2, d1, d2])


def test_a_break_waits_when_postponing_it_would_make_the_next_one_late() -> None:
    # As in test_schedule (earliest policy): the second break (802-851) would be late if
    # the first (801-1392) waited for the delivery, so both are taken at the pickup (#21).
    inst = line_instance(
        [order("o0", 1.3, 0.3, pw=(0, 1500), dw=(0, 5000)), order("o1", 1.3, 1.3)],
        [driver("d0", depot=1.6, shift=(0, 3635), breaks=[(802, 851, 51), (801, 1392, 2)])],
        break_policy="earliest",
    )
    idx = inst.nodes
    p0, d0, p1, d1 = idx.pickup(0), idx.delivery(0), idx.pickup(1), idx.delivery(1)
    state = IncrementalEvaluator(inst).route(0, [p0, d0])
    assert state.depart[1:3] == pytest.approx([300, 1854])  # service ends at the stops
    full = RouteEvaluator(inst)
    assert state.splice_feasible(1, [p1, d1], 1) == full.is_feasible(0, [p0, p1, d1, d0])


@pytest.mark.parametrize(
    ("delay", "feasible"), [(0.0, True), (1e-7, True), (0.5, False), (1.0, False)]
)
def test_join_respects_the_exact_latest_arrival(delay: float, feasible: bool) -> None:
    # o1's delivery is due at 200 s, exactly when it is reached. Inserting o2 at the
    # depot adds no travel, only o2's pickup service time.
    inst = line_instance(
        [order("o1", 0.1, 0.2, dw=(0, 200)), order("o2", 0.0, 0.0, pickup_service_time=delay)]
    )
    idx = inst.nodes
    route = [idx.pickup(0), idx.delivery(0)]
    state = IncrementalEvaluator(inst).route(0, route)
    p2, d2 = idx.pickup(1), idx.delivery(1)
    assert state.splice_feasible(0, [p2, d2], 1) is feasible
    assert RouteEvaluator(inst).is_feasible(0, [p2, d2, *route]) is feasible


def test_pinned_orders_only_fit_their_driver() -> None:
    inst = line_instance(
        [order("o1", 0.1, 0.2, driver_id="d2"), order("o2", 0.3, 0.4)],
        [driver("d1"), driver("d2")],
    )
    ev = IncrementalEvaluator(inst)
    p, d = inst.nodes.pickup(0), inst.nodes.delivery(0)
    d1, d2 = ev.route(0, []), ev.route(1, [])
    assert list(d1.pair_insertions(p, d)) == []
    assert d1.best_pair_insertion(p, d) is None
    assert not d1.splice_feasible(0, [p, d], 1)
    assert d2.splice_feasible(0, [p, d], 1)
    assert len(list(d2.pair_insertions(p, d))) == 1
    with pytest.raises(ValueError, match="pinned to another driver"):
        ev.route(0, [p, d])


def test_unpinned_instances_skip_the_pin_check() -> None:
    assert IncrementalEvaluator(line_instance([order("o1", 0.1, 0.2)])).pinned is None


def test_join_moves_a_flexible_break_to_another_leg() -> None:
    # Alone, o1 lets the break wait until after the return (back at 400, window open to
    # 500). With o2 added at the end, the break must go on a leg after o1's delivery
    # (due at 250): taking it when its window opens, at o1's pickup, would make that late.
    inst = line_instance(
        [order("o1", 0.1, 0.2, dw=(0, 250)), order("o2", 0.5, 0.6)],
        [driver("d1", breaks=[(100, 500, 100)])],
        break_policy="flexible",
    )
    idx = inst.nodes
    p2, d2 = idx.pickup(1), idx.delivery(1)
    state = IncrementalEvaluator(inst).route(0, [idx.pickup(0), idx.delivery(0)])
    assert state.splice_feasible(2, [p2, d2], 3)
    best = state.best_pair_insertion(p2, d2)
    assert best is not None
    assert best[1:] == (2, 2)
    assert best[0] == pytest.approx(800)
